"""The weekly draft from start to finish, at made-up times."""

import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Item,
    ItemEffect,
    ItemSet,
    Match,
    MatchCandidate,
    MatchParticipant,
    OfferEntry,
    Player,
    PlayerAccount,
    PlayerMatchStats,
    Region,
    ReviewItem,
    ReviewKind,
    Stat,
    Team,
    Tournament,
    TournamentEvent,
    TournamentTeam,
    User,
    UserRole,
    UserScore,
    UserTeam,
    UserTeamPlayer,
    Week,
)
from dl_fantasy.models.scoring import ITEM_PRICES
from dl_fantasy.routers.items import delete_item
from dl_fantasy.routers.tournaments import delete_tournament
from dl_fantasy.services import rosters, scoring, seed, weeks
from dl_fantasy.services.draft import changes, drafting, offers, qualifiers, user_teams
from dl_fantasy.services.sync import schedule

type MakeUser = Callable[[UserRole], TestClient]

# Wednesday. Europe starts at 21:00 UTC and the other regions follow.
EU_START = datetime(2027, 1, 6, 21, tzinfo=UTC)
STARTS = {
    Region.EU: EU_START,
    Region.NA: EU_START + timedelta(hours=3),
    Region.APAC: EU_START + timedelta(hours=36),
}
LENGTH = timedelta(hours=5)
AFTER = EU_START + timedelta(days=3)


class Clock:
    def __init__(self) -> None:
        self.at = EU_START - timedelta(days=2)

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(weeks, "now", clock)
    return clock


def _add_event(
    db: Session, region: Region, number: int, starts_at: datetime, teams: list[Team]
) -> Tournament:
    tournament = Tournament(name=f"#{number} {region}", region=region)
    db.add(tournament)
    db.flush()
    db.add(
        TournamentEvent(
            tournament_id=tournament.id,
            region=region,
            series_number=number,
            starts_at=starts_at,
            ends_at=starts_at + LENGTH,
        )
    )
    for team in teams:
        db.add(TournamentTeam(tournament_id=tournament.id, team_id=team.id))
    db.flush()
    return tournament


def _add_match(
    db: Session,
    tournament: Tournament,
    a: Team,
    b: Team,
    *,
    winner: Team | None = None,
    stats: bool = True,
) -> Match:
    """A match in which everyone on both teams gets 10 kills."""
    event = db.scalar(
        select(TournamentEvent).where(TournamentEvent.tournament_id == tournament.id)
    )
    assert event is not None
    match = Match(
        date_played=event.starts_at, team1=a, team2=b, tournament_id=tournament.id
    )
    db.add(match)
    db.flush()
    if winner is not None:
        match.valve_match_id = match.id
        db.add(
            MatchCandidate(
                valve_match_id=match.id,
                started_at=event.starts_at,
                winning_side=0 if winner is a else 1,
                data={},
            )
        )
    for player in [*a.players, *b.players] if stats else []:
        db.add(PlayerMatchStats(player_id=player.id, match_id=match.id, kills=10))
    return match


class Night:
    """Three regions with three teams of six each, and last week's results."""

    def __init__(self, db: Session, known: int) -> None:
        self.teams: dict[Region, list[Team]] = {}
        self.events: dict[Region, Tournament] = {}
        for region, starts_at in STARTS.items():
            teams = [Team(name=f"{region}{i}") for i in range(3)]
            for team in teams:
                team.players = [Player(name=f"{team.name}-{i}") for i in range(6)]
            db.add_all(teams)
            db.flush()
            self.teams[region] = teams
            last = _add_event(db, region, 1, starts_at - timedelta(days=7), teams)
            # Team 0 plays twice, 1 and 2 once each.
            _add_match(db, last, teams[0], teams[1])
            # Winning the final takes two games, but these are all that count here.
            _add_match(db, last, teams[0], teams[2], winner=teams[2])
            _add_match(db, last, teams[0], teams[2], winner=teams[2], stats=False)
            self.events[region] = _add_event(db, region, 2, starts_at, teams[:known])
        item_set = ItemSet(name="Default", is_active=True)
        db.add(item_set)
        db.flush()
        db.add_all(
            [
                Item(item_set_id=item_set.id, name="Cheap", price=800),
                Item(
                    item_set_id=item_set.id,
                    name="Double",
                    price=1600,
                    effects=[ItemEffect(stat=Stat.KILLS, multiplier=2.0)],
                ),
            ]
        )
        db.commit()


@pytest.fixture()
def night(db: Session, clock: Clock) -> Night:
    """Every team is known."""
    return Night(db, known=3)


@pytest.fixture()
def early(db: Session, clock: Clock) -> Night:
    """The qualifiers haven't been played."""
    return Night(db, known=2)


def _draft(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/draft")
    assert response.status_code == 200, response.text
    return response.json()


def _post(client: TestClient, action: str, **payload: int) -> dict[str, Any]:
    response = client.post(f"/api/draft/{action}", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _refused(client: TestClient, action: str, **payload: int) -> str:
    response = client.post(f"/api/draft/{action}", json=payload)
    assert response.status_code == 400, response.text
    return response.json()["detail"]


def _pick(client: TestClient, draft: dict[str, Any], choice: int = 0) -> dict[str, Any]:
    return _post(client, "accept", offer_id=draft["offer_id"], choice=choice)


def _set_souls(db: Session, souls: int) -> None:
    db.expire_all()
    team = db.scalars(select(UserTeam).order_by(UserTeam.id.desc())).first()
    assert team is not None
    team.souls = souls
    db.commit()


def _set_offer(db: Session, *entries: dict[str, Any]) -> None:
    db.expire_all()
    team = db.scalars(select(UserTeam).order_by(UserTeam.id.desc())).first()
    assert team is not None
    blank: dict[str, Any] = {
        "player_id": None,
        "qualifier_id": None,
        "known_team_ids": [],
        "price": 800,
        "item_ids": [],
    }
    team.offer = [OfferEntry(**{**blank, **entry}) for entry in entries]
    db.commit()


# --- Offers, prices and souls ---


def test_first_visit_starts_a_team_with_the_budget(user_client, night: Night):
    draft = _draft(user_client)

    assert (draft["souls"], draft["team"]["players"]) == (24000, [])
    assert [p["choice"] for p in draft["offer"]] == [0, 1, 2]
    assert len({p["id"] for p in draft["offer"]}) == 3
    # Reloading is not a free re-roll.
    assert _draft(user_client) == draft


def test_prices_are_last_weeks_games_plus_items(db: Session, night: Night):
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    pool = offers.build_pool(db, plan)
    twice = {p.id for teams in night.teams.values() for p in teams[0].players}
    item_prices = {item.id: item.price for item in pool.items}

    assert len(pool.prices) == 54
    for player_id, price in pool.prices.items():
        assert price == (1600 if player_id in twice else 800)
    for _ in range(50):
        for entry in offers.make_offer(pool, set()):
            assert entry["player_id"] is not None
            assert len(entry["item_ids"]) <= 2
            assert entry["price"] == pool.prices[entry["player_id"]] + sum(
                item_prices[i] for i in entry["item_ids"]
            )


def test_better_items_are_rarer_on_players_with_more_games():
    items = [
        Item(id=10 * price + n, price=price)
        for price in ITEM_PRICES
        # How many items share a price must not matter.
        for n in range(8 if price == 800 else 2)
    ]
    # Priced for 0 or 1, 2, 3, 4 and 6 games.
    pool = offers.Pool(
        prices={1: 800, 2: 1600, 3: 2400, 4: 3200, 6: 4800}, qualifiers={}, items=items
    )
    rng = random.Random(1)
    seen: dict[int, list[int]] = {player_id: [] for player_id in pool.prices}
    for _ in range(4000):
        for entry in offers.make_offer(pool, set(), rng=rng):
            assert entry["player_id"] is not None
            assert len(set(entry["item_ids"])) == len(entry["item_ids"]) <= 2
            seen[entry["player_id"]] += entry["item_prices"]

    best = {id_: prices.count(6400) / len(prices) for id_, prices in seen.items()}
    assert best[1] > best[2] > best[3] > best[4]
    assert best[1] == pytest.approx(0.4, abs=0.05)
    assert best[6] == pytest.approx(best[4], abs=0.03)


def test_players_get_items_that_still_fit():
    """Instead of drawing an expensive one and leaving it out."""
    items = [Item(id=price, price=price) for price in ITEM_PRICES]
    pool = offers.Pool(prices={1: 800}, qualifiers={}, items=items)
    rng = random.Random(1)
    made = [offers.make_offer(pool, set(), 2400, rng)[0] for _ in range(2000)]
    assert max(entry["price"] for entry in made) == 2400
    # Only those who were to have no items at all: one in three.
    empty = sum(not entry["item_ids"] for entry in made) / len(made)
    assert empty == pytest.approx(1 / 3, abs=0.04)


def test_every_item_price_has_odds():
    for odds in offers.ITEM_ODDS.values():
        assert set(odds) == set(ITEM_PRICES)
        assert sum(odds.values()) == 100


def test_offers_explain_their_prices(
    user_client, admin_client, db: Session, night: Night
):
    _draft(user_client)
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    pool = offers.build_pool(db, plan)
    twice = next(id for id, price in pool.prices.items() if price == 1600)
    once = next(id for id, price in pool.prices.items() if price == 800)
    _set_offer(
        db,
        # Items 1 and 2 cost 800 and 1600.
        {
            "player_id": twice,
            "price": 4000,
            "item_ids": [2, 1],
            "item_prices": [1600, 800],
        },
        {"player_id": once, "price": 1600, "item_ids": [1]},
        {"qualifier_id": night.events[Region.NA].id, "item_ids": [1]},
    )

    def parts() -> list[list[tuple[str, int]]]:
        return [
            [(part["label"], part["price"]) for part in player["price_parts"]]
            for player in _draft(user_client)["offer"]
        ]

    explained = parts()
    assert explained[0][0] == ("2 games last week", 1600)
    assert sorted(price for _, price in explained[0][1:]) == [800, 1600]
    assert explained[1] == [("Player", 800), ("Cheap", 800)]
    assert explained[2] == [("Player", 800), ("Cheap", 0)]

    # The offer keeps its price, so its parts have to as well.
    admin_client.patch("/api/items/1", json={"price": 6400})
    assert parts()[0] == explained[0]


def test_players_without_games_cost_the_minimum(db: Session, night: Night):
    newcomer = Player(name="New", team_id=night.teams[Region.EU][0].id)
    db.add(newcomer)
    db.commit()
    plan = weeks.current(db, weeks.now())
    assert plan is not None

    assert offers.build_pool(db, plan).prices[newcomer.id] == 800


def test_prices_skip_weeks_without_results(
    db: Session, night: Night, clock: Clock, user_client
):
    _add_event(
        db,
        Region.EU,
        3,
        EU_START + timedelta(days=7),
        night.teams[Region.EU],
    )
    db.commit()
    plan = weeks.plans(db)[-1]
    assert plan.starts_on == date(2027, 1, 11)

    assert set(offers.build_pool(db, plan).prices.values()) == {800, 1600}


def test_only_this_weeks_teams_are_offered(db: Session, night: Night):
    team = Team(name="Elsewhere", players=[Player(name=f"E{i}") for i in range(6)])
    db.add(team)
    db.commit()
    plan = weeks.current(db, weeks.now())
    assert plan is not None

    pool = offers.build_pool(db, plan)

    assert not pool.prices.keys() & {p.id for p in team.players}


def test_drafting_pays_and_keeps_the_items(user_client, night: Night):
    draft = _draft(user_client)
    offered = draft["offer"][1]

    after = _pick(user_client, draft, 1)

    (drafted,) = after["team"]["players"]
    assert (drafted["id"], drafted["price"]) == (offered["id"], offered["price"])
    assert drafted["items"] == offered["items"]
    assert after["souls"] == 24000 - offered["price"]
    assert after["offer_id"] != draft["offer_id"]
    assert offered["id"] not in {p["id"] for p in after["offer"]}


def test_stale_and_invalid_picks_are_refused(user_client, night: Night):
    draft = _draft(user_client)
    offer_id = draft["offer_id"]
    assert "part of this offer" in _refused(
        user_client, "accept", offer_id=offer_id, choice=3
    )
    _pick(user_client, draft)

    for action, more in (("accept", {"choice": 0}), ("reroll", {})):
        message = _refused(user_client, action, offer_id=offer_id, **more)
        assert message == "Offer not found or no longer active"


def test_too_expensive_players_are_refused(user_client, db: Session, night: Night):
    draft = _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 1600})
    _set_souls(db, 1599)

    message = _refused(user_client, "accept", offer_id=draft["offer_id"], choice=0)

    assert message == "Not enough souls"
    assert _draft(user_client)["souls"] == 1599


def test_reroll_costs_800(user_client, night: Night):
    offers._RANDOM.seed(1)
    draft = _draft(user_client)

    after = _post(user_client, "reroll", offer_id=draft["offer_id"])

    assert after["souls"] == 23200
    assert after["offer"] != draft["offer"]


def test_selling_refunds_half_and_keeps_the_offer(
    user_client, db: Session, night: Night
):
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 3200})
    after_pick = _pick(user_client, _draft(user_client))
    (drafted,) = after_pick["team"]["players"]

    sold = _post(user_client, "sell", slot_id=drafted["slot_id"])

    assert sold["souls"] == 24000 - 3200 + 1600
    assert sold["team"]["players"] == []
    assert sold["offer"] == after_pick["offer"]
    # They can come up again.
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    assert player.id in offers.build_pool(db, plan).prices
    assert _refused(user_client, "sell", slot_id=drafted["slot_id"]) == (
        "Player is not on your team"
    )


def test_full_team_gets_no_offers_and_cannot_sell(
    user_client, db: Session, night: Night
):
    draft = _draft(user_client)
    _set_souls(db, 1_000_000)
    for _ in range(6):
        draft = _pick(user_client, draft)

    assert len(draft["team"]["players"]) == 6
    assert (draft["offer"], draft["autofilled"]) == ([], False)
    assert _draft(user_client)["offer"] == []

    slot = draft["team"]["players"][0]["slot_id"]
    assert "complete" in _refused(user_client, "sell", slot_id=slot)


# --- Running out of souls ---


def test_running_out_fills_the_team_and_ends_the_draft(
    user_client, db: Session, night: Night
):
    draft = _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 1600, "item_ids": [1]})
    _set_souls(db, 2300)

    after = _pick(user_client, draft)

    first, *others = after["team"]["players"]
    assert (after["souls"], after["autofilled"], after["offer"]) == (700, True, [])
    assert (first["id"], len(first["items"])) == (player.id, 1)
    assert len({p["id"] for p in after["team"]["players"]}) == 6
    assert all(p["items"] == [] and p["price"] == 0 for p in others)
    # Otherwise the free players would be free re-rolls.
    assert "final" in _refused(user_client, "sell", slot_id=others[0]["slot_id"])


def test_offers_stay_within_reach(user_client, db: Session, night: Night):
    """Nobody costs more than the user has after selling their whole team."""
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    pool = offers.build_pool(db, plan)
    for reach in (800, 1600, 3000):
        made = [offers.make_offer(pool, set(), reach) for _ in range(100)]
        assert max(e["price"] for offer in made for e in offer) <= reach
        assert all(len(offer) == 3 for offer in made)

    # Half of what the drafted player cost counts too, also after selling them.
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 1600})
    _set_souls(db, 3200)
    after = _pick(user_client, _draft(user_client))
    seen = set()
    for _ in range(40):
        _set_souls(db, 2400)  # and a re-roll makes it 1600
        after = _post(user_client, "reroll", offer_id=after["offer_id"])
        seen |= {p["price"] for p in after["offer"]}
    assert max(seen) == 2400
    slot = after["team"]["players"][0]["slot_id"]
    sold = _post(user_client, "sell", slot_id=slot)
    assert all(p["price"] <= sold["souls"] for p in sold["offer"])


def test_nobody_within_reach_fills_the_team(
    user_client, db: Session, night: Night, monkeypatch: pytest.MonkeyPatch
):
    """When everyone played several games, 800 souls may not be enough."""
    draft = _draft(user_client)
    _set_souls(db, 1600)
    build = offers.build_pool

    def expensive(*args) -> offers.Pool:
        pool = build(*args)
        return offers.Pool(dict.fromkeys(pool.prices, 2400), {}, pool.items)

    monkeypatch.setattr(drafting, "build_pool", expensive)
    after = _post(user_client, "reroll", offer_id=draft["offer_id"])
    assert (after["souls"], after["autofilled"]) == (800, True)
    assert len(after["team"]["players"]) == 6


def test_a_reroll_can_use_up_the_souls(user_client, db: Session, night: Night):
    draft = _draft(user_client)
    _set_souls(db, 1500)

    after = _post(user_client, "reroll", offer_id=draft["offer_id"])

    assert (after["souls"], after["autofilled"]) == (700, True)


def test_selling_with_few_souls_lets_the_user_decide(
    user_client, db: Session, night: Night
):
    _pick(user_client, _draft(user_client))
    assert "still afford" in _refused(user_client, "fill")
    (drafted,) = _draft(user_client)["team"]["players"]
    row = db.get_one(UserTeamPlayer, drafted["slot_id"])
    row.price = 800
    db.commit()
    _set_souls(db, 0)

    sold = _post(user_client, "sell", slot_id=drafted["slot_id"])
    assert (sold["souls"], sold["can_fill"], sold["autofilled"]) == (400, True, False)

    filled = _post(user_client, "fill")
    assert (len(filled["team"]["players"]), filled["autofilled"]) == (6, True)


# --- Corrections by admins ---


def _admin_draft(admin_client: TestClient) -> dict[str, Any]:
    week = admin_client.get("/api/weeks").json()[0]["id"]
    (draft,) = admin_client.get(f"/api/drafts?week_id={week}").json()
    return draft


@pytest.mark.parametrize(("reimburse", "back"), [(False, 0), (True, 1600)])
def test_admin_removes_a_player(
    user_client, admin_client, db: Session, night: Night, reimburse: bool, back: int
):
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 1600})
    _pick(user_client, _draft(user_client))
    draft = _admin_draft(admin_client)
    assert (draft["souls"], draft["players"][0]["name"]) == (22400, player.name)

    url = f"/api/drafts/{draft['id']}/players/{draft['players'][0]['slot_id']}"
    after = admin_client.delete(url, params={"reimburse": reimburse}).json()

    assert (after["souls"], after["players"]) == (22400 + back, [])
    mine = _draft(user_client)
    assert (mine["souls"], mine["team"]["players"]) == (22400 + back, [])
    assert len(mine["offer"]) == 3
    assert admin_client.delete(url, params={"reimburse": reimburse}).status_code == 409


def test_admin_reopens_a_team_filled_at_random(
    user_client, admin_client, db: Session, night: Night
):
    draft = _draft(user_client)
    _set_souls(db, 1500)
    _post(user_client, "reroll", offer_id=draft["offer_id"])
    team = _admin_draft(admin_client)
    assert team["autofilled"]

    first, second = team["players"][:2]
    admin_client.delete(
        f"/api/drafts/{team['id']}/players/{first['slot_id']}?reimburse=true"
    )
    admin_client.post(f"/api/drafts/{team['id']}/souls", json={"amount": 5000})

    mine = _draft(user_client)
    assert (mine["autofilled"], mine["souls"], mine["can_fill"]) == (False, 5700, False)
    assert all(p["price"] <= 5700 for p in mine["offer"])
    assert len(mine["offer"]) == 3
    # The free players that are left still can't be swapped for others.
    assert "free" in _refused(user_client, "sell", slot_id=second["slot_id"])


def test_admin_takes_souls_and_the_offer_stays_within_reach(
    user_client, admin_client, db: Session, night: Night
):
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "price": 9600})
    team = _admin_draft(admin_client)
    url = f"/api/drafts/{team['id']}/souls"

    assert admin_client.post(url, json={"amount": -24001}).status_code == 409
    assert admin_client.post(url, json={"amount": -22400}).json()["souls"] == 1600
    assert all(p["price"] <= 1600 for p in _draft(user_client)["offer"])


def test_admin_deletes_a_draft_and_the_user_starts_over(
    user_client, admin_client, db: Session, night: Night
):
    _pick(user_client, _draft(user_client))
    team = _admin_draft(admin_client)

    assert admin_client.delete(f"/api/drafts/{team['id']}").status_code == 204
    assert admin_client.delete(f"/api/drafts/{team['id']}").status_code == 404

    fresh = _draft(user_client)
    assert (fresh["souls"], fresh["team"]["players"]) == (24000, [])
    assert len(fresh["offer"]) == 3


def test_admin_changes_a_scored_team(
    user_client, admin_client, db: Session, clock: Clock, night: Night
):
    _draft(user_client)
    for player in night.teams[Region.EU][0].players[:2]:
        _set_offer(db, {"player_id": player.id})
        _pick(user_client, _draft(user_client))
    clock.at = AFTER
    _play(db, night, Region.EU)
    (week,) = admin_client.get("/api/weeks").json()
    score = f"/api/weeks/{week['starts_on']}/score"
    assert not admin_client.post(score).json()["outdated"]
    team = _admin_draft(admin_client)
    assert team["score"] == 60

    first, second = (
        f"/api/drafts/{team['id']}/players/{player['slot_id']}?reimburse=false"
        for player in team["players"]
    )
    admin_client.delete(first)
    assert admin_client.get("/api/weeks").json()[0]["outdated"]
    assert not admin_client.post(score).json()["outdated"]
    assert _admin_draft(admin_client)["score"] == 30

    # As if it was scored before denies were tracked.
    saved = db.scalars(select(UserScore)).one()
    (entry,) = saved.breakdown["players"]
    stats = {k: v for k, v in entry["stats"].items() if k != "denies"}
    saved.breakdown = {"players": [{**entry, "stats": stats}]}
    db.commit()
    assert not admin_client.get("/api/weeks").json()[0]["outdated"]
    # An empty team has no score to correct.
    admin_client.delete(second)
    assert _admin_draft(admin_client)["score"] is None
    assert user_client.get("/api/leaderboards").json()["rows"] == []


# --- Qualifying players ---


def test_qualifying_player_is_offered_while_a_team_is_unknown(
    db: Session, early: Night
):
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    pool = offers.build_pool(db, plan)

    offered = [e for _ in range(200) for e in offers.make_offer(pool, set())]

    unknown = [e for e in offered if e["player_id"] is None]
    assert {e["qualifier_id"] for e in unknown} == {t.id for t in early.events.values()}
    assert all(e["price"] == 800 and len(e["item_ids"]) == 1 for e in unknown)


def test_qualifying_player_becomes_real_once_the_team_is_known(
    user_client, admin_client, db: Session, early: Night, clock: Clock
):
    na = early.events[Region.NA]
    known, third = early.teams[Region.NA][:2], early.teams[Region.NA][2]
    entry = {
        "qualifier_id": na.id,
        "known_team_ids": [t.id for t in known],
        "item_ids": [1],
    }
    draft = _draft(user_client)
    for _ in range(3):
        _set_offer(db, entry)
        draft = _pick(user_client, _draft(user_client))
    names = [p["name"] for p in draft["team"]["players"]]
    assert names == ["Random NA qualifying player"] * 3

    clock.at = EU_START + timedelta(hours=1)  # also after the lock
    url = f"/api/tournaments/{na.id}"
    wrong = Team(name="Wrong", players=[Player(name=f"W{i}") for i in range(6)])
    db.add(wrong)
    db.commit()
    assert admin_client.patch(url, json={"add_team_ids": [wrong.id]}).status_code == 200
    mistaken = _draft(user_client)["team"]["players"]
    assert {p["team_id"] for p in mistaken} == {wrong.id}

    admin_client.patch(
        url, json={"add_team_ids": [third.id], "remove_team_ids": [wrong.id]}
    )

    players = _draft(user_client)["team"]["players"]
    assert {p["team_id"] for p in players} == {third.id}
    assert len({p["id"] for p in players}) == 3
    assert [p["qualifier_region"] for p in players] == ["NA"] * 3
    assert all(len(p["items"]) == 1 for p in players)


def test_known_qualifier_is_drafted_normally(db: Session, night: Night):
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    pool = offers.build_pool(db, plan)

    assert pool.qualifiers == {}
    assert night.teams[Region.NA][2].players[0].id in pool.prices


def test_qualifying_player_offered_before_and_drafted_after_the_qualifier(
    user_client, admin_client, db: Session, early: Night
):
    na = early.events[Region.NA]
    _draft(user_client)
    _set_offer(
        db,
        {
            "qualifier_id": na.id,
            "known_team_ids": [t.id for t in early.teams[Region.NA][:2]],
        },
    )
    third = early.teams[Region.NA][2].id
    admin_client.patch(f"/api/tournaments/{na.id}", json={"add_team_ids": [third]})

    after = _pick(user_client, _draft(user_client))

    assert after["team"]["players"][0]["team_id"] == third


def _qualifying(night: Night, region: Region) -> dict[str, Any]:
    return {
        "qualifier_id": night.events[region].id,
        "known_team_ids": [team.id for team in night.teams[region][:2]],
    }


def test_next_offer_never_has_the_qualifying_player_just_drafted(
    user_client, admin_client, db: Session, early: Night
):
    """Drafted after the qualifier, they turn into someone real at once."""
    third = early.teams[Region.NA][2]
    for player in third.players[1:]:
        player.team_id = None
    db.commit()
    _draft(user_client)
    _set_offer(db, _qualifying(early, Region.NA))
    # So that the next offer has to include everyone who is left.
    only = third.players[0].id
    url = f"/api/tournaments/{early.events[Region.NA].id}"
    admin_client.patch(url, json={"add_team_ids": [third.id]})

    draft = _pick(user_client, _draft(user_client))

    assert [p["id"] for p in draft["team"]["players"]] == [only]
    for _ in range(25):
        assert only not in {p["id"] for p in draft["offer"]}
        draft = _post(user_client, "reroll", offer_id=draft["offer_id"])
    _set_offer(db, {"player_id": only})
    offer_id = _draft(user_client)["offer_id"]
    assert "already" in _refused(user_client, "accept", offer_id=offer_id, choice=0)


def test_deleting_a_tournament_refunds_its_unknown_qualifying_players(
    user_client, admin_client, db: Session, early: Night
):
    na, apac = early.events[Region.NA], early.events[Region.APAC]
    _draft(user_client)
    for region in (Region.NA, Region.APAC):
        _set_offer(db, _qualifying(early, region))
        _pick(user_client, _draft(user_client))
    third = early.teams[Region.APAC][2].id
    admin_client.patch(f"/api/tournaments/{apac.id}", json={"add_team_ids": [third]})
    _set_offer(db, _qualifying(early, Region.NA))

    for tournament in (na, apac):
        admin_client.delete(f"/api/tournaments/{tournament.id}")

    draft = _draft(user_client)
    # The one who is known stays.
    assert [p["team_id"] for p in draft["team"]["players"]] == [third]
    assert draft["souls"] == 24000 - 800
    # And nobody can be drafted from it any more.
    assert all(p["qualifier_region"] in (None, "EU") for p in draft["offer"])


def test_wrong_team_leaves_no_qualifying_players_behind(
    user_client, admin_client, db: Session, early: Night
):
    na, wrong = early.events[Region.NA], early.teams[Region.NA][2]
    right = Team(name="Right", players=[Player(name=f"R{i}") for i in range(6)])
    db.add(right)
    db.commit()
    _draft(user_client)
    _set_offer(db, _qualifying(early, Region.NA))
    _pick(user_client, _draft(user_client))
    url = f"/api/tournaments/{na.id}"
    admin_client.patch(url, json={"add_team_ids": [wrong.id]})
    (player,) = _draft(user_client)["team"]["players"]
    admin_client.patch(f"/api/players/{player['id']}", json={"team_id": None})

    admin_client.patch(
        url, json={"add_team_ids": [right.id], "remove_team_ids": [wrong.id]}
    )

    (player,) = _draft(user_client)["team"]["players"]
    assert player["team_id"] == right.id


@pytest.mark.parametrize("on_offer", [False, True])
def test_replaced_known_team_is_not_the_qualifier(
    user_client, admin_client, db: Session, early: Night, on_offer: bool
):
    na = early.events[Region.NA]
    _, wrong, qualifier = early.teams[Region.NA]
    right = Team(name="Right", players=[Player(name=f"R{i}") for i in range(6)])
    db.add(right)
    db.commit()
    _draft(user_client)
    # Several, as only half of them would go wrong.
    for _ in range(5):
        _set_offer(db, _qualifying(early, Region.NA))
        if not on_offer:
            _pick(user_client, _draft(user_client))
    url = f"/api/tournaments/{na.id}"
    admin_client.patch(url, json={"remove_team_ids": [wrong.id]})
    admin_client.patch(url, json={"add_team_ids": [right.id]})
    if on_offer:
        _pick(user_client, _draft(user_client))

    admin_client.patch(url, json={"add_team_ids": [qualifier.id]})

    players = _draft(user_client)["team"]["players"]
    assert {p["team_id"] for p in players} == {qualifier.id}


@pytest.mark.parametrize("locked", [False, True])
def test_deleting_a_player_takes_them_off_teams(
    user_client,
    admin_client,
    db: Session,
    clock: Clock,
    night: Night,
    locked: bool,
):
    """With a refund until the lock, and without points left on the leaderboard."""
    player = night.teams[Region.EU][0].players[0].id
    _draft(user_client)
    _set_offer(db, {"player_id": player, "price": 4000})
    _pick(user_client, _draft(user_client))
    if locked:
        clock.at = AFTER
        _play(db, night, Region.EU)
        admin_client.post("/api/weeks/2027-01-04/score")
        assert user_client.get("/api/leaderboards").json()["rows"][0]["points"] == 30

    assert admin_client.delete(f"/api/players/{player}").status_code == 204

    draft = _draft(user_client)
    assert draft["team"]["players"] == []
    assert draft["souls"] == (20000 if locked else 24000)
    assert user_client.get("/api/leaderboards").json()["rows"] == []
    assert not admin_client.get("/api/weeks").json()[0]["outdated"]


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("how", ["no team", "idle team", "suggestion", "deleted team"])
def test_players_who_stop_playing_are_refunded_until_the_lock(
    user_client,
    admin_client,
    db: Session,
    clock: Clock,
    night: Night,
    how: str,
    locked: bool,
):
    idle = Team(name="Idle")
    entered = Team(name="Entered", players=[Player(name="Picked")])
    db.add_all([idle, entered])
    db.commit()
    eu = night.events[Region.EU].id
    admin_client.patch(f"/api/tournaments/{eu}", json={"add_team_ids": [entered.id]})
    picked = entered.players[0].id
    _draft(user_client)
    _set_offer(db, {"player_id": picked, "price": 4000})
    _pick(user_client, _draft(user_client))
    if locked:
        clock.at = EU_START + timedelta(minutes=30)

    if how == "deleted team":
        response = admin_client.delete(f"/api/teams/{entered.id}")
    elif how == "suggestion":
        item = ReviewItem(
            kind=ReviewKind.ROSTER,
            key="roster:x",
            payload={
                "player_id": picked,
                "from_team_id": entered.id,
                "to_team_id": idle.id,
                "effective_at": "2026-12-01T00:00:00+00:00",
            },
        )
        db.add(item)
        db.commit()
        response = admin_client.post(
            f"/api/review/suggestions/{item.id}/approve", json={}
        )
    else:
        response = admin_client.patch(
            f"/api/players/{picked}",
            json={
                "team_id": idle.id if how == "idle team" else None,
                "team_since": "2026-12-01T00:00:00Z",
            },
        )
    assert response.is_success, response.text

    draft = _draft(user_client)
    assert len(draft["team"]["players"]) == int(locked)
    assert draft["souls"] == (20000 if locked else 24000)


def test_player_who_moves_to_another_playing_team_stays(
    user_client, admin_client, db: Session, night: Night
):
    player = night.teams[Region.EU][0].players[0].id
    _draft(user_client)
    _set_offer(db, {"player_id": player})
    _pick(user_client, _draft(user_client))

    for change in (
        {"team_id": night.teams[Region.NA][0].id},
        {"name": "Renamed"},
    ):
        admin_client.patch(f"/api/players/{player}", json=change)

    assert [p["id"] for p in _draft(user_client)["team"]["players"]] == [player]


def test_qualifying_player_who_stops_playing_is_drawn_again(
    user_client, admin_client, db: Session, early: Night
):
    na, qualifier = early.events[Region.NA], early.teams[Region.NA][2]
    _draft(user_client)
    _set_offer(db, _qualifying(early, Region.NA))
    _pick(user_client, _draft(user_client))
    admin_client.patch(
        f"/api/tournaments/{na.id}", json={"add_team_ids": [qualifier.id]}
    )
    (before,) = _draft(user_client)["team"]["players"]

    admin_client.patch(
        f"/api/players/{before['id']}",
        json={"team_id": None, "team_since": "2026-12-01T00:00:00Z"},
    )

    draft = _draft(user_client)
    (after,) = draft["team"]["players"]
    assert after["id"] != before["id"]
    assert (after["team_id"], draft["souls"]) == (qualifier.id, 24000 - 800)


@pytest.mark.parametrize("locked", [False, True])
def test_removing_a_team_refunds_its_players_until_the_lock(
    user_client,
    admin_client,
    db: Session,
    clock: Clock,
    night: Night,
    locked: bool,
):
    na, (keep, _, wrong) = night.events[Region.NA], night.teams[Region.NA]
    _draft(user_client)
    for player, price in ((keep.players[0], 1600), (wrong.players[0], 4000)):
        _set_offer(db, {"player_id": player.id, "price": price, "item_ids": [2]})
        _pick(user_client, _draft(user_client))
    names = [keep.players[0].name, wrong.players[0].name]
    if locked:
        clock.at = EU_START + timedelta(minutes=30)

    admin_client.patch(
        f"/api/tournaments/{na.id}", json={"remove_team_ids": [wrong.id]}
    )

    draft = _draft(user_client)
    left = [p["name"] for p in draft["team"]["players"]]
    # Once locked they couldn't spend the souls, so nothing changes.
    assert left == (names if locked else names[:1])
    assert draft["souls"] == 24000 - 1600 - (4000 if locked else 0)


def test_removed_team_that_plays_in_another_region_is_not_refunded(
    user_client, admin_client, db: Session, night: Night
):
    moved = night.teams[Region.NA][2]
    _draft(user_client)
    _set_offer(db, {"player_id": moved.players[0].id})
    _pick(user_client, _draft(user_client))
    eu, na = night.events[Region.EU].id, night.events[Region.NA].id

    admin_client.patch(f"/api/tournaments/{eu}", json={"add_team_ids": [moved.id]})
    admin_client.patch(f"/api/tournaments/{na}", json={"remove_team_ids": [moved.id]})

    assert len(_draft(user_client)["team"]["players"]) == 1


# --- Weeks ---


def test_draft_locks_30_minutes_after_europe_starts(
    user_client, admin_client, clock: Clock, night: Night
):
    draft = _draft(user_client)
    clock.at = EU_START + timedelta(minutes=29)
    draft = _pick(user_client, draft)
    slot = draft["team"]["players"][0]["slot_id"]
    clock.at = EU_START + timedelta(minutes=30)

    offer_id = draft["offer_id"]
    for action, payload in (
        ("accept", {"offer_id": offer_id, "choice": 0}),
        ("reroll", {"offer_id": offer_id}),
        ("sell", {"slot_id": slot}),
        ("fill", {}),
    ):
        assert _refused(user_client, action, **payload) == (
            "This week's teams are locked"
        )
    assert len(_draft(user_client)["team"]["players"]) == 1
    # Admins can move the lock.
    admin_client.patch("/api/draft/settings", json={"lock_minutes": 60})
    assert _post(user_client, "sell", slot_id=slot)["team"]["players"] == []


def test_draft_info(client: TestClient, clock: Clock, night: Night):
    info = client.get("/api/draft/info").json()

    assert info["week"] == {
        "name": "Week of January 6, 2027",
        "starts_at": "2027-01-06T21:00:00Z",
        "locks_at": "2027-01-06T21:30:00Z",
        "status": "open",
    }
    assert [week["name"] for week in info["demo_weeks"]] == [
        "Week of December 30, 2026"
    ]
    assert info["twitch_channel"] == "deadlocknightshift"
    clock.at = EU_START + timedelta(minutes=30)
    assert client.get("/api/draft/info").json()["week"]["status"] == "locked"


def test_draft_waits_until_every_region_has_teams(
    user_client, db: Session, clock: Clock
):
    assert _draft(user_client)["team"] is None
    assert user_client.get("/api/draft/info").json()["week"] is None
    night = Night(db, known=1)

    assert user_client.get("/api/draft/info").json()["week"]["status"] == "waiting"
    assert _draft(user_client)["team"] is None
    assert "not open yet" in _refused(user_client, "reroll", offer_id=1)
    assert db.scalar(select(func.count(Week.id))) == 0
    assert night.events


def test_one_team_per_week(db: Session):
    user = User(steam_id="1")
    week = Week(starts_on=date(2027, 1, 4), budget=1)
    db.add_all([user, week])
    db.flush()
    db.add_all([UserTeam(name=n, user_id=user.id, week_id=week.id) for n in ("A", "B")])

    with pytest.raises(IntegrityError):
        db.commit()


def test_changed_budget_only_affects_later_weeks(
    make_user: MakeUser, admin_client, night: Night
):
    _draft(make_user(UserRole.STANDARD))
    saved = admin_client.patch(
        "/api/draft/settings",
        json={"budget": 8000, "twitch_channel": "https://www.twitch.tv/other/"},
    )
    assert saved.json()["twitch_channel"] == "other"

    assert _draft(make_user(UserRole.STANDARD))["souls"] == 24000
    assert admin_client.get("/api/draft/settings").json()["budget"] == 8000
    bad = {"twitch_channel": "https://evil.example/x"}
    assert admin_client.patch("/api/draft/settings", json=bad).status_code == 422


def test_teams_move_along_with_a_skipped_week(
    user_client, db: Session, clock: Clock, night: Night
):
    schedule.ensure_schedules(db)
    _pick(user_client, _draft(user_client))
    for tournament in night.events.values():
        event = schedule.event_of(db, tournament)
        assert event is not None
        schedule.skip_week(db, event, clock())
    db.commit()

    assert len(_draft(user_client)["team"]["players"]) == 1
    db.expire_all()
    assert db.scalars(select(Week.starts_on)).all() == [date(2027, 1, 11)]


def test_players_are_hidden_from_others_until_the_lock(
    client: TestClient, user_client, make_user: MakeUser, clock: Clock, night: Night
):
    draft = _pick(user_client, _draft(user_client))
    url = f"/api/user-teams/{draft['team']['id']}"
    other = make_user(UserRole.STANDARD)

    def seen(viewer: TestClient) -> tuple[bool, int]:
        team = viewer.get(url).json()
        return team["hidden"], len(team["players"])

    for viewer in (client, other):
        assert seen(viewer) == (True, 0)
    assert seen(user_client) == (False, 1)
    clock.at = EU_START + timedelta(hours=1)
    assert seen(client) == (False, 1)


# --- Scoring and the leaderboard ---


def _play(db: Session, night: Night, region: Region) -> None:
    teams = night.teams[region]
    _add_match(db, night.events[region], teams[0], teams[1])
    db.commit()


def _finish(db: Session, night: Night, region: Region) -> None:
    """The final, which team 1 wins against team 2. Nobody gets stats for it."""
    teams = night.teams[region]
    for _ in range(2):
        _add_match(
            db,
            night.events[region],
            teams[1],
            teams[2],
            winner=teams[1],
            stats=False,
        )
    db.commit()


def test_week_is_scored_over_every_region(
    make_user: MakeUser, admin_client, client, db: Session, clock: Clock, night: Night
):
    eu, na = night.teams[Region.EU], night.teams[Region.NA]
    users = [make_user(UserRole.STANDARD) for _ in range(3)]
    lineups = [
        [{"player_id": eu[0].players[0].id}, {"player_id": na[0].players[0].id}],
        [{"player_id": eu[0].players[1].id, "item_ids": [2]}],
        [{"player_id": eu[2].players[0].id}],
    ]
    for user, lineup in zip(users, lineups, strict=True):
        for entry in lineup:
            _draft(user)
            _set_offer(db, entry)
            _pick(user, _draft(user))
    # Looked, but drafted nobody.
    _draft(make_user(UserRole.STANDARD))
    week = admin_client.get("/api/weeks").json()[0]
    url = f"/api/weeks/{week['starts_on']}/score"
    assert (week["teams"], week["scored_at"]) == (3, None)
    assert admin_client.post(url).status_code == 409  # not locked

    clock.at = AFTER
    assert admin_client.post(url).status_code == 409  # no matches
    _play(db, night, Region.EU)
    _play(db, night, Region.NA)
    scored = admin_client.post(url).json()
    assert (scored["closed"], scored["outdated"]) == (False, False)
    assert scored["missing"] == ["EU", "NA", "APAC"]

    board = users[1].get("/api/leaderboards", params={"week_id": week["id"]}).json()
    # 10 kills at 3 points: two players; one with doubled kills; one who sat out.
    assert [(r["rank"], r["points"]) for r in board["rows"]] == [
        (1, 60),
        (1, 60),
        (3, 0),
    ]
    assert board["mine"] == board["rows"][1]
    assert client.get("/api/leaderboards").json()["mine"] is None

    team = client.get(f"/api/user-teams/{board['rows'][0]['user_team_id']}").json()
    assert team["score"] == 60
    assert [p["total"] for p in team["breakdown"]] == [30, 30]
    assert [p["games"] for p in team["breakdown"]] == [1, 1]
    assert team["week_starts_on"] == week["starts_on"]
    assert [p["slot_id"] for p in team["breakdown"]] == [
        p["slot_id"] for p in team["players"]
    ]


def test_results_of_a_scored_week(
    make_user: MakeUser, admin_client, client, db: Session, clock: Clock, night: Night
):
    eu = night.teams[Region.EU][0].players
    users = [make_user(UserRole.STANDARD) for _ in range(2)]
    for user, entry in zip(
        users,
        [{"player_id": eu[0].id, "item_ids": [2]}, {"player_id": eu[1].id}],
        strict=True,
    ):
        _draft(user)
        _set_offer(db, entry)
        _pick(user, _draft(user))
    week = admin_client.get("/api/weeks").json()[0]
    url = f"/api/weeks/{week['starts_on']}/score"
    clock.at = AFTER
    _play(db, night, Region.EU)
    assert users[0].get("/api/user-teams/mine").json() == []
    admin_client.post(url)

    # Only their own.
    (best,), (worst,) = (user.get("/api/user-teams/mine").json() for user in users)
    assert (best["points"], worst["points"], best["final"]) == (60, 30, False)
    assert best["standing"] == {"rank": 1, "drafts": 2, "percentile": 100}
    assert worst["standing"] == {"rank": 2, "drafts": 2, "percentile": 0}

    # Anyone can see how it came about.
    shown = client.get(f"/api/user-teams/{best['user_team_id']}").json()
    assert (shown["standing"], shown["final"]) == (best["standing"], False)
    assert shown["other_scores"] == [30]
    (player,) = shown["breakdown"]
    assert (player["base_total"], player["total"]) == (30, 60)
    assert player["item_points"] == [
        {"item_id": 2, "name": "Double", "icon": None, "points": 30}
    ]

    admin_client.post(f"{url}?close=true")
    assert users[0].get("/api/user-teams/mine").json()[0]["final"]

    # Scored before items were broken down.
    score = db.scalars(select(UserScore)).first()
    assert score is not None
    keep = {"slot_id", "player_id", "player_name", "items", "stats", "points", "total"}
    score.breakdown = {
        "players": [
            {key: value for key, value in entry.items() if key in keep}
            for entry in score.breakdown["players"]
        ]
    }
    db.commit()
    old = client.get(f"/api/user-teams/{score.user_team_id}").json()
    assert "item_points" not in old["breakdown"][0]
    assert not admin_client.get("/api/weeks").json()[0]["outdated"]

    # Without events there is no week to link to, though the score stays.
    for event in db.scalars(select(TournamentEvent)):
        event.series_number = None
    db.commit()
    gone = users[0].get(f"/api/user-teams/{best['user_team_id']}").json()
    assert (gone["score"], gone["week_name"], gone["week_starts_on"]) == (
        60,
        None,
        None,
    )


def test_hidden_teams_have_no_result(
    user_client, client, db: Session, clock: Clock, night: Night
):
    team = _pick(user_client, _draft(user_client))["team"]
    shown = client.get(f"/api/user-teams/{team['id']}").json()
    assert (shown["hidden"], shown["score"], shown["standing"]) == (True, None, None)
    assert shown["other_scores"] == []


def test_scoring_again_replaces_and_never_touches_other_weeks(
    user_client, admin_client, db: Session, clock: Clock, night: Night
):
    eu = night.teams[Region.EU]
    _draft(user_client)
    _set_offer(db, {"player_id": eu[0].players[0].id})
    _pick(user_client, _draft(user_client))
    clock.at = AFTER
    _play(db, night, Region.EU)
    (week,) = admin_client.get("/api/weeks").json()
    admin_client.post(f"/api/weeks/{week['starts_on']}/score")

    # A late match shows up as outdated, and scoring again picks it up.
    _play(db, night, Region.EU)
    assert admin_client.get("/api/weeks").json()[0]["outdated"]
    admin_client.post(f"/api/weeks/{week['starts_on']}/score?close=true")
    db.expire_all()
    assert [s.total for s in db.scalars(select(UserScore))] == [60]

    # Next week, the same user drafts anew and both weeks count.
    later = EU_START + timedelta(days=7)
    night.events[Region.EU] = _add_event(db, Region.EU, 3, later, eu)
    db.commit()
    assert _draft(user_client)["team"]["players"] == []
    _set_offer(db, {"player_id": eu[0].players[0].id})
    _pick(user_client, _draft(user_client))
    clock.at = later + timedelta(days=3)
    _play(db, night, Region.EU)
    admin_client.post(
        f"/api/weeks/{admin_client.get('/api/weeks').json()[0]['starts_on']}/score"
    )

    board = user_client.get("/api/leaderboards").json()
    assert (board["mine"]["points"], len(board["weeks"])) == (90, 2)

    # Each week lists only its own matches.
    url = f"/api/players/{eu[0].players[0].id}"
    played = [
        user_client.get(f"{url}/weeks/{starts_on}").json()
        for starts_on in ("2027-01-04", "2027-01-11")
    ]
    assert [week["week_name"] for week in played] == [THIS_WEEK, NEXT_WEEK]
    assert [len(week["matches"]) for week in played] == [2, 1]
    # The two oldest are from the week before both.
    everything = user_client.get(f"{url}/matches").json()
    assert [m for week in reversed(played) for m in week["matches"]] == everything[:-2]
    assert user_client.get(f"{url}/weeks/2027-01-18").status_code == 404
    db.expire_all()
    assert [s.total for s in db.scalars(select(UserScore))] == [60, 30]


def _shown(client: TestClient) -> tuple[str, str]:
    week = client.get("/api/draft/info").json()["week"]
    return week["name"], week["status"]


def _add_next_week(db: Session) -> dict[Region, Tournament]:
    events = {
        region: _add_event(db, region, 3, starts_at + timedelta(days=7), [])
        for region, starts_at in STARTS.items()
    }
    db.commit()
    return events


THIS_WEEK = "Week of January 6, 2027"
NEXT_WEEK = "Week of January 13, 2027"


def test_next_draft_opens_once_every_region_is_scored(
    user_client, admin_client, db: Session, clock: Clock, night: Night
):
    _pick(user_client, _draft(user_client))
    following = _add_next_week(db)
    entered = night.teams[Region.EU][0].id
    db.add(TournamentTeam(tournament_id=following[Region.EU].id, team_id=entered))
    db.commit()
    clock.at = AFTER
    url = "/api/weeks/2027-01-04/score"

    for region, missing in (
        (Region.EU, ["NA", "APAC"]),
        (Region.NA, ["APAC"]),
        (Region.APAC, []),
    ):
        assert _shown(user_client) == (THIS_WEEK, "locked")
        _play(db, night, region)
        _finish(db, night, region)
        # Having the matches isn't enough: they have to be scored.
        assert _shown(user_client) == (THIS_WEEK, "locked")
        assert admin_client.post(url).json()["missing"] == missing

    # The finalists are in, except where an admin already entered a team.
    plan = weeks.current(db, clock())
    assert plan is not None and plan.name == NEXT_WEEK
    assert weeks.team_ids(db, plan) == {
        following[Region.EU].id: {entered},
        following[Region.NA].id: {t.id for t in night.teams[Region.NA][1:]},
        following[Region.APAC].id: {t.id for t in night.teams[Region.APAC][1:]},
    }
    assert _shown(user_client) == (NEXT_WEEK, "waiting")
    second = night.teams[Region.EU][1].id
    admin_client.patch(
        f"/api/tournaments/{following[Region.EU].id}", json={"add_team_ids": [second]}
    )
    assert _shown(user_client) == (NEXT_WEEK, "open")
    # Correcting a match later doesn't take the open draft away.
    match = db.scalars(select(Match).order_by(Match.id.desc())).first()
    assert match is not None
    admin_client.delete(f"/api/matches/{match.id}")
    assert _shown(user_client) == (NEXT_WEEK, "open")


def test_undecided_final_is_missing(db: Session, night: Night):
    teams = night.teams[Region.EU]
    event = night.events[Region.EU]
    _play(db, night, Region.EU)
    _add_match(db, event, teams[1], teams[2], winner=teams[1])
    _add_match(db, event, teams[2], teams[1], winner=teams[2])
    db.commit()
    assert weeks.finalists(db, event.id) is None
    _add_match(db, event, teams[1], teams[2], winner=teams[2])
    db.commit()
    assert weeks.finalists(db, event.id) == {teams[1].id, teams[2].id}


def test_missing_semifinal_is_noticed_without_its_team(
    db: Session, clock: Clock, early: Night
):
    """The admin forgot to enter the qualifier, who played the semifinal."""
    event, teams = early.events[Region.EU], early.teams[Region.EU]
    for _ in range(2):
        _add_match(db, event, teams[0], teams[1], winner=teams[0])
    db.commit()
    plan = weeks.current(db, clock())
    assert plan is not None
    assert Region.EU in weeks.missing_results(db, plan)
    _add_match(db, event, teams[1], teams[2])
    # Before the final.
    match = db.scalars(select(Match).order_by(Match.id.desc())).first()
    assert match is not None
    match.date_played -= timedelta(hours=1)
    db.commit()
    assert Region.EU not in weeks.missing_results(db, plan)


def test_next_draft_also_waits_when_nobody_drafted(
    client: TestClient, db: Session, clock: Clock, night: Night
):
    """Its prices would be wrong for regions whose matches aren't in."""
    _add_next_week(db)
    clock.at = AFTER
    for region in Region:
        assert _shown(client) == (THIS_WEEK, "locked")
        _play(db, night, region)
        _finish(db, night, region)
    assert _shown(client)[0] == NEXT_WEEK


@pytest.mark.parametrize("drafted", [True, False])
def test_admin_closes_a_week_without_matches(
    user_client, admin_client, db: Session, clock: Clock, night: Night, drafted: bool
):
    if drafted:
        _pick(user_client, _draft(user_client))
    _add_next_week(db)
    url = "/api/weeks/2027-01-04/score"
    clock.at = EU_START + timedelta(hours=1)
    assert admin_client.post(url, params={"close": True}).status_code == 409
    clock.at = AFTER
    (week,) = admin_client.get("/api/weeks").json()
    assert (week["name"], week["closed"]) == (THIS_WEEK, False)
    assert admin_client.post(url).status_code == 409

    assert admin_client.post(url, params={"close": True}).json()["closed"]

    assert _shown(user_client)[0] == NEXT_WEEK
    board = user_client.get("/api/leaderboards").json()
    assert [row["points"] for row in board["rows"]] == ([0] if drafted else [])
    assert len(board["weeks"]) == int(drafted)


def test_lock_follows_the_first_event(
    user_client, admin_client, clock: Clock, night: Night
):
    """Otherwise people could draft from a region that has already played."""
    later = (EU_START + timedelta(days=3)).isoformat()
    url = f"/api/tournaments/{night.events[Region.EU].id}"
    admin_client.patch(url, json={"starts_at": later})
    clock.at = STARTS[Region.NA] + timedelta(minutes=29)
    assert _shown(user_client)[1] == "open"
    clock.at = STARTS[Region.NA] + timedelta(minutes=30)
    assert _shown(user_client)[1] == "locked"


def test_teams_move_along_with_changed_start_times(
    user_client, admin_client, db: Session, night: Night
):
    _pick(user_client, _draft(user_client))
    for region, days in ((Region.EU, 7), (Region.NA, 7), (Region.APAC, 7)):
        admin_client.patch(
            f"/api/tournaments/{night.events[region].id}",
            json={"starts_at": (STARTS[region] + timedelta(days=days)).isoformat()},
        )
        assert len(_draft(user_client)["team"]["players"]) == 1
    assert admin_client.get("/api/weeks").json()[0]["teams"] == 1


def test_week_is_outdated_once_a_qualifying_player_is_known(
    user_client, admin_client, db: Session, clock: Clock, early: Night
):
    na, teams = early.events[Region.NA], early.teams[Region.NA]
    _draft(user_client)
    _set_offer(db, _qualifying(early, Region.NA))
    _pick(user_client, _draft(user_client))
    clock.at = AFTER
    _add_match(db, na, teams[0], teams[2])
    db.commit()
    url = "/api/weeks/2027-01-04/score"
    assert not admin_client.post(url).json()["outdated"]

    admin_client.patch(
        f"/api/tournaments/{na.id}", json={"add_team_ids": [teams[2].id]}
    )

    assert admin_client.get("/api/weeks").json()[0]["outdated"]
    admin_client.post(url)
    assert user_client.get("/api/leaderboards").json()["mine"]["points"] == 30


def test_balance(admin_client, night: Night):
    balance = admin_client.get("/api/scores/balance").json()

    # Last week: 2 matches of 12 players in 3 regions.
    assert (balance["games"], balance["average_stats"]["kills"]) == (72, 10)
    prices = {p["name"]: p["price"] for p in balance["players"]}
    assert (prices["EU0-0"], prices["EU1-0"]) == (1600, 800)
    assert {p["points_per_game"] for p in balance["players"]} == {30}


# --- The demo, items and deletions ---


def test_demo_drafts_and_scores_without_saving(
    client: TestClient, db: Session, night: Night
):
    offer = client.post("/api/demo/offer", json={"player_ids": []}).json()
    picked = offer[0]
    rest = client.post("/api/demo/fill", json={"player_ids": [picked["id"]]}).json()
    assert len({picked["id"], *(p["id"] for p in rest)}) == 6
    assert all(p["price"] == 0 and p["items"] == [] for p in rest)

    result = client.post(
        "/api/demo/score",
        json={"players": [{"player_id": p["id"]} for p in [picked, *rest]]},
    ).json()

    assert len(result["players"]) == 6
    # Everyone played at least once last week.
    assert result["total"] == sum(p["total"] for p in result["players"]) >= 180
    assert result["sample_size"] == len(result["other_scores"]) == 500
    assert result["other_scores"] == sorted(result["other_scores"])
    assert 0 <= result["percentile"] <= 100
    for model in (Week, UserTeam, UserScore):
        assert db.scalar(select(func.count()).select_from(model)) == 0


def test_demo_for_an_earlier_week(
    client: TestClient, db: Session, clock: Clock, night: Night
):
    """The week after `night` gets results too, with only one match."""
    _play(db, night, Region.EU)
    clock.at += timedelta(days=14)
    latest, earlier = client.get("/api/draft/info").json()["demo_weeks"]
    player = night.teams[Region.NA][0].players[0]

    def total(**week: str) -> float:
        lineup = {"players": [{"player_id": player.id}], **week}
        return client.post("/api/demo/score", json=lineup).json()["total"]

    # North America only played in the earlier week.
    assert total(week=earlier["starts_on"]) > 0
    assert total(week=latest["starts_on"]) == total() == 0
    # Each week has its own prices: nobody has played before the earlier one.
    offer = client.post("/api/demo/offer", json={"week": earlier["starts_on"]}).json()
    assert all(p["price_parts"][0]["label"] == "Player" for p in offer)
    unplayed = {"week": "2020-01-06"}
    assert client.post("/api/demo/offer", json=unplayed).status_code == 404


def test_demo_names_players_who_did_not_play(
    client: TestClient, db: Session, night: Night
):
    bench = Player(name="Bench", team_id=night.teams[Region.EU][0].id)
    db.add(bench)
    db.commit()
    lineup = {"players": [{"player_id": bench.id}]}
    (scored,) = client.post("/api/demo/score", json=lineup).json()["players"]
    assert (scored["player_name"], scored["total"]) == ("Bench", 0)


def test_demo_compares_with_the_same_drafts_every_time(
    client: TestClient, night: Night
):
    best = night.teams[Region.EU][0].players
    bench = night.teams[Region.EU][1].players[:1]

    def percentile(players: list[Player], items: list[int]) -> float:
        lineup = [{"player_id": p.id, "item_ids": items} for p in players]
        response = client.post("/api/demo/score", json={"players": lineup})
        return response.json()["percentile"]

    # Everyone who played twice, with doubled kills.
    assert percentile(best, [2]) == percentile(best, [2]) > 95
    assert percentile(bench, []) < 5


def test_demo_without_results(client: TestClient):
    assert client.post("/api/demo/offer", json={}).status_code == 404


def test_item_prices_are_the_in_game_tiers(admin_client):
    assert admin_client.post("/api/items", json={"name": "A"}).json()["price"] == 800
    patched = admin_client.patch("/api/items/1", json={"price": 6400})
    assert patched.json()["price"] == 6400
    assert admin_client.patch("/api/items/1", json={"price": 1000}).status_code == 422


def test_deleted_player_or_item_leaves_the_offer(
    user_client, admin_client, db: Session, night: Night
):
    draft = _draft(user_client)
    keep, gone = night.teams[Region.EU][0].players[:2]
    _set_offer(db, {"player_id": keep.id, "item_ids": [1, 2]})
    admin_client.delete("/api/items/2")
    (shown,) = _draft(user_client)["offer"]
    assert [i["id"] for i in shown["items"]] == [1]

    _set_offer(db, {"player_id": gone.id})
    admin_client.delete(f"/api/players/{gone.id}")
    fresh = _draft(user_client)
    assert len(fresh["offer"]) == 3
    assert fresh["offer_id"] != draft["offer_id"]


def test_deleted_item_lowers_the_price(
    user_client, admin_client, db: Session, night: Night
):
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    offer = {"player_id": player.id, "price": 4000, "item_ids": [2, 1]}
    # With and without the prices that older offers don't have.
    _set_offer(db, {**offer, "item_prices": [1600, 800]}, offer)
    admin_client.delete("/api/items/2")

    for shown in _draft(user_client)["offer"]:
        assert shown["price"] == 2400
        assert [p["price"] for p in shown["price_parts"]] == [1600, 800]


def test_only_the_active_set_is_offered(
    user_client, admin_client, db: Session, night: Night
):
    _draft(user_client)
    player = night.teams[Region.EU][0].players[0]
    _set_offer(db, {"player_id": player.id, "item_ids": [1, 2]})
    entry = {"name": "New", "price": 800, "effects": []}
    created = admin_client.post(
        "/api/item-sets", json={"name": "Second", "items": [entry]}
    ).json()
    pool = offers.build_pool(db, weeks.plans(db)[-1])
    assert [item.name for item in pool.items] == ["Cheap", "Double"]

    admin_client.post(f"/api/item-sets/{created['id']}/activate")

    db.expire_all()
    pool = offers.build_pool(db, weeks.plans(db)[-1])
    assert [item.name for item in pool.items] == ["New"]
    # Players on offer or drafted keep what they have, until the set is deleted.
    (shown,) = _draft(user_client)["offer"]
    assert [item["name"] for item in shown["items"]] == ["Cheap", "Double"]
    drafted = _pick(user_client, _draft(user_client))["team"]["players"][0]
    assert [item["name"] for item in drafted["items"]] == ["Cheap", "Double"]

    assert admin_client.delete("/api/item-sets/1").status_code == 204
    (drafted,) = _draft(user_client)["team"]["players"]
    assert drafted["items"] == []


def test_simultaneous_picks_take_one_player(
    own_engine: Engine, monkeypatch: pytest.MonkeyPatch, clock: Clock
):
    with Session(own_engine) as db:
        Night(db, known=3)
        user = User(steam_id="drafter")
        db.add(user)
        db.commit()
        user_id = user.id
        offer_id = drafting.get_draft(db, user_id).offer_id

    pay = drafting._pay

    def slowly(team: UserTeam, price: int) -> None:
        # Between checking the offer and using it up.
        time.sleep(0.2)
        pay(team, price)

    monkeypatch.setattr(drafting, "_pay", slowly)
    start = threading.Barrier(2)

    def accept(choice: int) -> bool:
        with Session(own_engine) as db:
            start.wait()
            try:
                drafting.accept(db, user_id, offer_id, choice)
            except user_teams.DraftError:
                return False
            return True

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(accept, [0, 1])) == [False, True]
    with Session(own_engine) as db:
        (row,) = db.scalars(select(UserTeamPlayer)).all()
        team = db.scalars(select(UserTeam)).one()
        assert team.souls == 24000 - (row.price or 0)


@pytest.mark.parametrize("always", [False, True])
def test_admin_action_starts_over_when_a_user_was_faster(
    own_engine: Engine, monkeypatch: pytest.MonkeyPatch, clock: Clock, always: bool
):
    with Session(own_engine) as db:
        Night(db, known=3)
        user = User(steam_id="drafter")
        db.add(user)
        db.commit()
        user_id = user.id
        team = drafting.get_draft(db, user_id)
        saved = db.scalars(select(UserTeam)).one()
        saved.offer = [{**entry, "item_ids": [1]} for entry in saved.offer]
        db.commit()
    forget = changes.forget_item
    calls = 0

    def beaten(db: Session, item: Item) -> None:
        """A user re-rolls after this read their draft and before it saves."""
        nonlocal calls
        calls += 1
        forget(db, item)
        if calls == 1 or always:
            with Session(own_engine) as other:
                row = other.scalars(select(UserTeam)).one()
                row.souls -= 800
                other.commit()

    monkeypatch.setattr(changes, "forget_item", beaten)
    with Session(own_engine) as db:
        if always:
            with pytest.raises(HTTPException) as error:
                delete_item(item_id=1, db=db)
            assert error.value.status_code == 409
        else:
            delete_item(item_id=1, db=db)
    with Session(own_engine) as db:
        row = db.scalars(select(UserTeam)).one()
        assert (db.get(Item, 1) is None) == (not always)
        # The user's change is kept.
        assert row.souls == team.souls - 800 * (3 if always else 1)
        assert calls == (3 if always else 2)


def test_deleting_a_tournament_while_a_user_sells_its_player(
    own_engine: Engine, monkeypatch: pytest.MonkeyPatch, clock: Clock
):
    with Session(own_engine) as db:
        night = Night(db, known=2)
        user = User(steam_id="drafter")
        db.add(user)
        db.commit()
        drafting.get_draft(db, user.id)
        team = db.scalars(select(UserTeam)).one()
        team.roster.append(UserTeamPlayer(price=800, **_qualifying(night, Region.NA)))
        db.commit()
        tournament_id = night.events[Region.NA].id
    take_back = user_teams.take_back
    sold = False

    def beaten(*args, **kwargs) -> None:
        nonlocal sold
        if not sold:
            sold = True
            with Session(own_engine) as other:
                other.delete(other.scalars(select(UserTeamPlayer)).one())
                other.commit()
        take_back(*args, **kwargs)

    monkeypatch.setattr(qualifiers, "take_back", beaten)
    with Session(own_engine) as db:
        delete_tournament(tournament_id=tournament_id, db=db)
    assert sold
    with Session(own_engine) as db:
        assert db.get(Tournament, tournament_id) is None
        # They were paid for the sale only, not refunded as well.
        assert db.scalars(select(UserTeam)).one().souls == 24000


# --- Stand-ins ---


def _stats_for(db: Session, match: Match, player: Player, kills: int) -> None:
    db.add(PlayerMatchStats(player_id=player.id, match_id=match.id, kills=kills))
    db.commit()


def _out(
    admin: TestClient, absent: Player | None, player: Player | None, **more: Any
) -> dict[str, Any]:
    """Out for this week's European Night Shift."""
    team = more.pop("team", None) or (absent.team if absent else None)
    payload = {
        "team_id": team.id,
        "absent_id": None if absent is None else absent.id,
        "player_id": None if player is None else player.id,
        "starts_at": EU_START.isoformat(),
        "ends_at": (EU_START + LENGTH).isoformat(),
        **more,
    }
    response = admin.post("/api/stand-ins", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _spare(db: Session, name: str = "Spare") -> Player:
    player = Player(name=name)
    db.add(player)
    db.commit()
    return player


def _pool(db: Session) -> offers.Pool:
    plan = weeks.current(db, weeks.now())
    assert plan is not None
    return offers.build_pool(db, plan)


def test_stand_in_is_offered_instead_and_the_absent_player_is_kept(
    user_client, admin_client, db: Session, night: Night
):
    team = night.teams[Region.EU][0]
    absent, spare = team.players[0], _spare(db)
    _draft(user_client)
    _set_offer(db, {"player_id": absent.id, "price": 4000})
    _pick(user_client, _draft(user_client))

    entry = _out(admin_client, absent, spare)
    assert (entry["status"], entry["player"]["name"]) == ("upcoming", "Spare")

    prices = _pool(db).prices
    assert absent.id not in prices and prices[spare.id] == 800
    draft = _draft(user_client)
    assert [p["id"] for p in draft["team"]["players"]] == [absent.id]
    assert draft["souls"] == 20000

    # The stand-in's points are theirs already.
    pool = _pool(db)
    for _ in range(30):
        offered = offers.random_fill(pool, {absent.id}, 100)
        assert spare.id not in {e["player_id"] for e in offered}
    _set_offer(db, {"player_id": spare.id})
    offer = _draft(user_client)["offer"]
    assert offer and spare.id not in {p["id"] for p in offer}


def test_offered_stand_in_shows_the_team_they_play_for(
    user_client, admin_client, db: Session, night: Night
):
    team = night.teams[Region.EU][0]
    spare = _spare(db)
    _out(admin_client, team.players[0], spare)
    _draft(user_client)
    _set_offer(db, {"player_id": spare.id})
    draft = _draft(user_client)
    assert draft["offer"][0]["team_id"] == team.id
    assert _pick(user_client, draft)["team"]["players"][0]["team_id"] == team.id


@pytest.mark.parametrize("change", ["delete", "replace"])
def test_drafted_stand_in_who_no_longer_plays_is_refunded(
    user_client, admin_client, db: Session, night: Night, change: str
):
    spare, other = _spare(db), _spare(db, "Other")
    entry = _out(admin_client, night.teams[Region.EU][0].players[0], spare)
    _draft(user_client)
    _set_offer(db, {"player_id": spare.id, "price": 4000})
    _pick(user_client, _draft(user_client))

    url = f"/api/stand-ins/{entry['id']}"
    if change == "delete":
        assert admin_client.delete(url).status_code == 204
    else:
        response = admin_client.patch(url, json={"player_id": other.id})
        assert response.json()["player"]["name"] == "Other"

    draft = _draft(user_client)
    assert (draft["souls"], draft["team"]["players"]) == (24000, [])


def test_only_events_that_start_in_the_period_count(
    admin_client, db: Session, night: Night
):
    absent = night.teams[Region.EU][0].players[0]
    entry = _out(admin_client, absent, None)
    url = f"/api/stand-ins/{entry['id']}"
    later = (EU_START + timedelta(seconds=1)).isoformat()
    before = (EU_START - timedelta(days=9)).isoformat()

    def is_out(**changes: str | None) -> bool:
        response = admin_client.patch(url, json=changes)
        assert response.status_code == 200, response.text
        return absent.id not in _pool(db).prices

    assert is_out()
    assert not is_out(starts_at=later)
    # The end itself doesn't count, and without one it goes on.
    assert not is_out(starts_at=before, ends_at=EU_START.isoformat())
    assert is_out(ends_at=later)
    assert is_out(ends_at=None)


def test_points_of_the_stand_in_count_for_missed_matches(
    user_client, admin_client, client, db: Session, clock: Clock, night: Night
):
    teams = night.teams[Region.EU]
    absent, spare = teams[0].players[0], _spare(db)
    _draft(user_client)
    _set_offer(db, {"player_id": absent.id, "item_ids": [2]})
    team_id = _pick(user_client, _draft(user_client))["team"]["id"]
    clock.at = AFTER
    tournament = night.events[Region.EU]
    played = _add_match(db, tournament, teams[0], teams[1], stats=False)
    missed = _add_match(db, tournament, teams[0], teams[2], stats=False)
    elsewhere = _add_match(db, tournament, teams[1], teams[2], stats=False)
    _stats_for(db, played, absent, 1)
    # In the first match both played, so only the absent player's own kill counts.
    _stats_for(db, played, spare, 100)
    _stats_for(db, missed, spare, 7)
    _stats_for(db, elsewhere, spare, 100)
    week = admin_client.get("/api/weeks").json()[0]
    score = f"/api/weeks/{week['starts_on']}/score"

    def scored() -> dict[str, Any]:
        (row,) = client.get(f"/api/user-teams/{team_id}").json()["breakdown"]
        return row

    assert admin_client.post(score).json()["outdated"] is False
    # Kills give 3 points, and the item doubles them.
    assert (scored()["total"], scored()["stand_ins"]) == (6, [])

    # Recorded after the lock: nobody is paid back, and scoring again adds the points.
    _out(admin_client, absent, spare)
    assert admin_client.get("/api/weeks").json()[0]["outdated"] is True
    assert admin_client.post(score).json()["outdated"] is False
    row = scored()
    assert (row["total"], row["games"]) == (48, 2)
    assert row["stand_ins"] == [{"id": spare.id, "name": "Spare", "games": 1}]

    url = f"/api/players/{absent.id}/weeks/{week['starts_on']}"
    matches = client.get(url).json()["matches"]
    assert {
        m["match_id"]: m["stand_in"] and m["stand_in"]["name"] for m in matches
    } == {played.id: None, missed.id: "Spare"}


def test_missing_without_a_stand_in_scores_nothing_and_is_not_refunded(
    user_client, admin_client, db: Session, clock: Clock, night: Night
):
    absent = night.teams[Region.EU][0].players[0]
    _draft(user_client)
    _set_offer(db, {"player_id": absent.id, "price": 4000})
    _pick(user_client, _draft(user_client))
    _out(admin_client, absent, None)
    draft = _draft(user_client)
    assert (draft["souls"], len(draft["team"]["players"])) == (20000, 1)


def test_leaving_the_team_still_refunds_someone_who_is_out(
    user_client, admin_client, db: Session, night: Night
):
    absent = night.teams[Region.EU][0].players[0]
    _draft(user_client)
    _set_offer(db, {"player_id": absent.id, "price": 4000})
    _pick(user_client, _draft(user_client))
    _out(admin_client, absent, None)
    response = admin_client.patch(
        f"/api/players/{absent.id}",
        json={"team_id": None, "team_since": "2026-12-01T00:00:00Z"},
    )
    assert response.status_code == 200
    assert _draft(user_client)["souls"] == 24000


def test_qualifying_player_who_is_out_is_not_picked(
    user_client, admin_client, db: Session, early: Night
):
    eu = early.events[Region.EU]
    team = early.teams[Region.EU][2]
    # Everyone but one is out, so there is one to get.
    for player in team.players[1:]:
        _out(admin_client, player, None)
    _draft(user_client)
    known = [team.id for team in early.teams[Region.EU][:2]]
    _set_offer(db, {"qualifier_id": eu.id, "known_team_ids": known})
    _pick(user_client, _draft(user_client))
    admin_client.patch(f"/api/tournaments/{eu.id}", json={"add_team_ids": [team.id]})
    (drafted,) = _draft(user_client)["team"]["players"]
    assert drafted["id"] == team.players[0].id

    # Being out as well doesn't take them away.
    _out(admin_client, team.players[0], None)
    (drafted,) = _draft(user_client)["team"]["players"]
    assert drafted["id"] == team.players[0].id


def test_contradicting_entries_are_refused(admin_client, db: Session, night: Night):
    team, other = night.teams[Region.EU][:2]
    absent, spare = team.players[0], _spare(db)
    base = {"team_id": team.id, "starts_at": EU_START.isoformat()}

    def refused(**payload: Any) -> str:
        response = admin_client.post("/api/stand-ins", json=base | payload)
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    assert "Choose who" in refused()
    assert "themselves" in refused(absent_id=absent.id, player_id=absent.id)
    assert "after the start" in refused(
        absent_id=absent.id, ends_at=EU_START.isoformat()
    )
    assert "isn't on this team" in refused(absent_id=other.players[0].id)
    _out(admin_client, absent, spare)
    assert "already has an entry" in refused(absent_id=absent.id)
    assert "already has an entry" in refused(
        absent_id=team.players[1].id, player_id=spare.id
    )
    # Right after the first one ends is fine.
    end = (EU_START + LENGTH).isoformat()
    _out(admin_client, absent, spare, starts_at=end, ends_at=None)
    assert (
        admin_client.post(
            "/api/stand-ins", json={**base, "team_id": 9999, "absent_id": absent.id}
        ).status_code
        == 404
    )


def test_deleting_players_and_teams_cleans_up_entries(
    admin_client, client, db: Session, night: Night
):
    idle = Team(name="Idle", players=[Player(name="A"), Player(name="B")])
    db.add(idle)
    db.commit()
    a, b = idle.players
    spare = _spare(db)
    first = _out(admin_client, a, spare)
    second = _out(admin_client, b, None)

    assert admin_client.delete(f"/api/players/{spare.id}").status_code == 204
    entries = {row["id"]: row for row in client.get("/api/stand-ins").json()}
    assert entries[first["id"]]["player"] is None
    assert admin_client.delete(f"/api/players/{b.id}").status_code == 204
    assert second["id"] not in {r["id"] for r in client.get("/api/stand-ins").json()}
    assert admin_client.delete(f"/api/teams/{idle.id}").status_code == 204
    assert client.get("/api/stand-ins").json() == []


def test_unrecorded_absences(admin_client, db: Session, night: Night):
    teams = night.teams[Region.EU]
    absent, spare = teams[0].players[0], _spare(db)
    match = _add_match(db, night.events[Region.EU], teams[0], teams[1], stats=False)
    lineup = [(p, 0) for p in teams[0].players[1:]] + [(p, 1) for p in teams[1].players]
    rows = [(p.id, side) for p, side in [*lineup, (spare, 0)]] + [(None, 0)]
    for account_id, (player_id, side) in enumerate(rows, start=1):
        db.add(
            MatchParticipant(
                match_id=match.id, account_id=account_id, side=side, player_id=player_id
            )
        )
    db.commit()

    (row,) = admin_client.get("/api/stand-ins/unrecorded").json()
    assert row["team"]["name"] == teams[0].name
    assert [p["id"] for p in row["missing"]] == [absent.id]
    assert [p["id"] for p in row["extra"]] == [spare.id]
    assert row["unknown"] == [{"account_id": len(rows), "match_ids": [match.id]}]

    _out(admin_client, absent, spare)
    assert admin_client.get("/api/stand-ins/unrecorded").json() == []


def test_demo_only_offers_players_who_played(
    client: TestClient, admin_client, db: Session, night: Night
):
    eu = night.teams[Region.EU]
    last = db.scalar(select(Match).where(Match.team1_id == eu[0].id))
    assert last is not None and last.tournament_id is not None
    absent, spare = eu[1].players[0], _spare(db)
    # They were replaced, though nobody recorded it.
    row = db.scalar(
        select(PlayerMatchStats).where(PlayerMatchStats.player_id == absent.id)
    )
    assert row is not None
    row.player_id = spare.id
    row.kills = 7
    bench = Player(name="Bench", team_id=eu[0].id)
    db.add(bench)
    db.commit()

    def drafted() -> set[int]:
        plan = weeks.with_results(db, weeks.now())[0]
        return set(offers.build_past_pool(db, plan).prices)

    assert spare.id in drafted()
    assert not {absent.id, bench.id} & drafted()
    lineup = {"players": [{"player_id": absent.id}]}

    def score() -> dict[str, Any]:
        response = client.post("/api/demo/score", json=lineup)
        assert response.status_code == 200, response.text
        return response.json()["players"][0]

    assert score()["total"] == 0
    start = EU_START - timedelta(days=7)
    _out(
        admin_client,
        absent,
        spare,
        starts_at=start.isoformat(),
        ends_at=(start + LENGTH).isoformat(),
    )
    assert spare.id in drafted() and absent.id not in drafted()
    assert score()["total"] == 21
    assert score()["stand_ins"][0]["name"] == "Spare"


def test_history_of_teams_and_players(admin_client, client, db: Session, night: Night):
    old, new = night.teams[Region.EU][:2]
    mover, spare = old.players[0], _spare(db)
    moved = datetime(2026, 12, 20, tzinfo=UTC)
    admin_client.patch(
        f"/api/players/{mover.id}",
        json={"team_id": new.id, "team_since": moved.isoformat()},
    )
    _out(admin_client, old.players[1], spare)

    history = client.get(f"/api/teams/{old.id}/history").json()
    (past,) = history["past_players"]
    assert (past["player"]["id"], past["since"]) == (mover.id, None)
    assert datetime.fromisoformat(past["until"]) == moved
    assert [r["player"]["name"] for r in history["stand_ins"]] == ["Spare"]
    assert client.get(f"/api/teams/{new.id}/history").json()["past_players"] == []

    spells = client.get(f"/api/players/{mover.id}/history").json()
    assert [(s["team"]["id"], s["until"] is None) for s in spells] == [
        (new.id, True),
        (old.id, False),
    ]
    (spell,) = client.get(f"/api/players/{spare.id}/history").json()
    assert spell["stand_in"] and spell["replaced"]["id"] == old.players[1].id


def test_undoing_roster_moves(user_client, admin_client, db: Session, night: Night):
    old, new = night.teams[Region.EU][:2]
    idle = Team(name="Idle")
    db.add(idle)
    db.commit()
    player = old.players[0]
    for team, day in ((new, 20), (idle, 21)):
        response = admin_client.patch(
            f"/api/players/{player.id}",
            json={"team_id": team.id, "team_since": f"2026-12-{day}T00:00:00Z"},
        )
        assert response.status_code == 200

    last, first = admin_client.get("/api/roster-moves").json()
    assert (last["to_team"]["id"], last["can_undo"]) == (idle.id, True)
    assert (first["to_team"]["id"], first["can_undo"]) == (new.id, False)
    assert admin_client.delete(f"/api/roster-moves/{first['id']}").status_code == 409
    for move, team in ((last, new), (first, old)):
        assert admin_client.delete(f"/api/roster-moves/{move['id']}").is_success
        db.expire_all()
        assert player.team_id == team.id
    assert admin_client.get("/api/roster-moves").json() == []


# Longer than one event.
WHILE = {"starts_at": "2026-12-25T00:00:00Z", "ends_at": None}


def test_games_of_a_drafted_stand_in_count_once(
    user_client, admin_client, client, db: Session, clock: Clock, night: Night
):
    """They could draft both before anyone knew that one would replace the other."""
    teams = night.teams[Region.EU]
    absent, other = teams[0].players[0], teams[1].players[0]
    for player in (absent, other):
        _draft(user_client)
        _set_offer(db, {"player_id": player.id})
        team_id = _pick(user_client, _draft(user_client))["team"]["id"]
    _out(admin_client, absent, other)
    assert len(_draft(user_client)["team"]["players"]) == 2

    clock.at = AFTER
    match = _add_match(db, night.events[Region.EU], teams[0], teams[2], stats=False)
    _stats_for(db, match, other, 7)
    week = admin_client.get("/api/weeks").json()[0]
    scored = admin_client.post(f"/api/weeks/{week['starts_on']}/score").json()
    assert scored["outdated"] is False
    rows = client.get(f"/api/user-teams/{team_id}").json()["breakdown"]
    assert [(r["total"], r["games"], r["stand_ins"]) for r in rows] == [
        (0, 0, []),
        (21, 1, []),
    ]

    scheme = seed.ensure_default_scheme(db)
    alone, both = scoring.lineup_totals(
        db, scheme, [[(absent.id, [])], [(absent.id, []), (other.id, [])]], [match.id]
    )
    assert alone == both == 21


def test_stand_in_is_free_again_once_the_player_changed_teams(
    admin_client, db: Session, night: Night
):
    old, new = night.teams[Region.EU][:2]
    absent, spare = old.players[0], _spare(db)
    _out(admin_client, absent, spare, **WHILE)
    assert spare.id in _pool(db).without_replaced({absent.id})
    admin_client.patch(
        f"/api/players/{absent.id}",
        json={"team_id": new.id, "team_since": "2026-12-28T00:00:00Z"},
    )
    pool = _pool(db)
    assert {spare.id, absent.id} <= pool.prices.keys()
    assert spare.id not in pool.without_replaced({absent.id})


def test_helping_a_team_that_does_not_play_changes_nothing(
    user_client, admin_client, db: Session, night: Night
):
    idle = Team(name="Idle")
    db.add(idle)
    db.commit()
    team = night.teams[Region.EU][0]
    player = team.players[0]
    _out(admin_client, None, player, team=idle, **WHILE)
    assert player.id in _pool(db).prices
    _draft(user_client)
    _set_offer(db, {"player_id": player.id})
    assert _draft(user_client)["offer"][0]["team_id"] == team.id


def test_standing_in_elsewhere_leaves_out_the_own_stand_in(
    admin_client, db: Session, night: Night
):
    one, two, three = night.teams[Region.EU]
    player, spare = one.players[0], _spare(db)
    _out(admin_client, player, spare)
    _out(admin_client, None, player, team=two)
    event = night.events[Region.EU]
    missed = _add_match(db, event, one, three, stats=False)
    played = _add_match(db, event, two, three, stats=False)
    _stats_for(db, missed, spare, 5)
    _stats_for(db, played, player, 5)
    loaded = scoring.load_stats_for_matches(db, [missed.id, played.id])
    assert [row.match_id for row in loaded.rows(player.id, set())] == [played.id]
    # So whoever has the player can get their stand-in as well.
    assert spare.id not in _pool(db).without_replaced({player.id})


def test_entry_can_be_ended_after_the_player_left(
    admin_client, db: Session, night: Night
):
    absent = night.teams[Region.EU][0].players[0]
    entry = _out(admin_client, absent, None, **WHILE)
    admin_client.patch(
        f"/api/players/{absent.id}",
        json={"team_id": None, "team_since": WHILE["starts_at"]},
    )
    url = f"/api/stand-ins/{entry['id']}"
    # As the form sends it: everything, also what stays the same.
    same = {"absent_id": absent.id, "starts_at": WHILE["starts_at"]}
    ended = admin_client.patch(url, json={**same, "ends_at": "2026-12-30T00:00:00Z"})
    assert ended.status_code == 200, ended.text
    moved = admin_client.patch(url, json={"starts_at": "2026-12-26T00:00:00Z"})
    assert moved.status_code == 400


def test_move_from_a_deleted_team_cannot_be_undone(
    admin_client, db: Session, night: Night
):
    gone = Team(name="Gone", players=[Player(name="Z")])
    db.add(gone)
    db.commit()
    assert admin_client.delete(f"/api/teams/{gone.id}").status_code == 204
    (move,) = admin_client.get("/api/roster-moves").json()
    assert (move["from_deleted_team"], move["can_undo"]) == (True, False)
    response = admin_client.delete(f"/api/roster-moves/{move['id']}")
    assert response.status_code == 409
    assert "deleted" in response.json()["detail"]


@pytest.mark.parametrize("how", ["tournament", "event", "skip"])
def test_stand_ins_move_along_with_their_event(
    user_client,
    admin_client,
    db: Session,
    night: Night,
    how: str,
):
    team = night.teams[Region.EU][0]
    absent, spare = team.players[0], _spare(db)
    schedule.ensure_schedules(db)
    following = _add_event(
        db, Region.EU, 3, EU_START + timedelta(days=7), night.teams[Region.EU]
    )
    db.commit()
    week = {"starts_at": (EU_START + timedelta(days=7)).isoformat()}
    end = (EU_START + timedelta(days=7) + LENGTH).isoformat()
    first = _out(admin_client, absent, spare)
    second = _out(admin_client, absent, spare, **week, ends_at=end)
    by_hand = _out(admin_client, team.players[1], None, **WHILE)
    _draft(user_client)
    _set_offer(db, {"player_id": spare.id, "price": 4000})
    _pick(user_client, _draft(user_client))

    event = db.scalar(
        select(TournamentEvent).where(
            TournamentEvent.tournament_id == night.events[Region.EU].id
        )
    )
    assert event is not None
    start = EU_START - timedelta(minutes=30)
    if how == "tournament":
        response = admin_client.patch(
            f"/api/tournaments/{event.tournament_id}",
            json={"starts_at": start.isoformat()},
        )
    elif how == "event":
        response = admin_client.patch(
            f"/api/review/events/{event.id}", json={"starts_at": start.isoformat()}
        )
    else:
        slot = schedule.get_schedule(db, Region.EU)
        slot.next_date = date(2027, 1, 20)
        db.commit()
        # The route asks for the real time, which may be after these events.
        schedule.skip_week(db, event, weeks.now())
        db.commit()
        response = admin_client.get("/api/stand-ins")
        start = EU_START + timedelta(days=7)
    assert response.is_success, response.text

    rows = {r["id"]: r for r in admin_client.get("/api/stand-ins").json()}
    starts = {id_: datetime.fromisoformat(r["starts_at"]) for id_, r in rows.items()}
    moved = timedelta(days=14 if how == "skip" else 7)
    assert starts[first["id"]] == start
    assert starts[second["id"]] == EU_START + moved
    assert starts[by_hand["id"]] == datetime(2026, 12, 25, tzinfo=UTC)
    db.expire_all()
    for tournament in (event.tournament, following):
        moved_event = schedule.event_of(db, tournament)
        assert moved_event is not None
        lineup = rosters.Lineup(db)
        assert lineup(spare, moved_event.starts_at, {team.id}) == team.id


def _unknown_in_final(db: Session, night: Night) -> tuple[Match, Player]:
    """Team 0 plays without its first player, and with account 777."""
    teams = night.teams[Region.EU]
    match = _add_match(db, night.events[Region.EU], teams[0], teams[1], stats=False)
    known = [(p.id, 0) for p in teams[0].players[1:]]
    known += [(p.id, 1) for p in teams[1].players]
    for account_id, (player_id, side) in enumerate(known, start=1):
        db.add(PlayerAccount(player_id=player_id, account_id=account_id))
        db.add(
            MatchParticipant(
                match_id=match.id, account_id=account_id, side=side, player_id=player_id
            )
        )
    db.add(MatchParticipant(match_id=match.id, account_id=777, side=0, kills=7))
    db.commit()
    return match, teams[0].players[0]


def test_stand_in_can_be_added_with_their_account(
    admin_client, db: Session, night: Night
):
    match, absent = _unknown_in_final(db, night)
    url = "/api/stand-ins/unknown-accounts"
    (row,) = admin_client.get(url).json()
    assert row["team_id"] == absent.team_id
    assert row["unknown"] == [{"account_id": 777, "match_ids": [match.id]}]
    assert absent.id not in row["played"]

    entry = _out(admin_client, absent, None, new_player_name=" New ", account_id=777)
    assert entry["player"]["name"] == "New"
    player = db.get(Player, entry["player"]["id"])
    assert player is not None
    assert (player.account_id, player.team_id) == (777, None)
    # The match they already played counts at once.
    (stats,) = scoring.load_stats_for_matches(db, [match.id]).rows(absent.id, set())
    assert stats.kills == 7
    assert admin_client.get(url).json() == []


def test_account_can_be_linked_to_a_stand_in_who_was_saved_before(
    admin_client, db: Session, night: Night
):
    match, absent = _unknown_in_final(db, night)
    spare = _spare(db)
    entry = _out(admin_client, absent, spare)
    assert not scoring.load_stats_for_matches(db, [match.id]).rows(absent.id, set())
    # Recorded, but the account still shows up as unknown.
    assert len(admin_client.get("/api/stand-ins/unknown-accounts").json()) == 1
    missed = admin_client.get("/api/stand-ins/unrecorded").json()
    assert spare.id not in {p["id"] for row in missed for p in row["missing"]}

    response = admin_client.patch(
        f"/api/stand-ins/{entry['id']}", json={"account_id": 777}
    )

    assert response.status_code == 200, response.text
    db.expire_all()
    assert spare.account_id == 777
    assert scoring.load_stats_for_matches(db, [match.id]).rows(absent.id, set())


def test_refused_stand_ins_add_no_players_or_accounts(
    admin_client, db: Session, night: Night
):
    _, absent = _unknown_in_final(db, night)
    _spare(db)
    base = {
        "team_id": absent.team_id,
        "absent_id": absent.id,
        "starts_at": EU_START.isoformat(),
    }
    for payload, status, detail in (
        ({"new_player_name": "sPARE"}, 409, "called Spare"),
        ({"new_player_name": "New", "account_id": 1}, 409, "already assigned"),
        ({"account_id": 777}, 400, "Choose who stands in"),
        (
            {"new_player_name": "New", "ends_at": "2026-01-01T00:00:00Z"},
            400,
            "after the start",
        ),
    ):
        response = admin_client.post("/api/stand-ins", json=base | payload)
        assert response.status_code == status, response.text
        assert detail in response.json()["detail"]
    db.expire_all()
    assert db.scalar(select(Player.id).where(Player.name == "New")) is None
    assert admin_client.get("/api/stand-ins").json() == []


def test_new_player_can_replace_the_stand_in_when_nobody_is_out(
    admin_client, db: Session, night: Night
):
    team = night.teams[Region.EU][0]
    entry = _out(admin_client, None, _spare(db), team=team)
    response = admin_client.patch(
        f"/api/stand-ins/{entry['id']}",
        json={"absent_id": None, "player_id": None, "new_player_name": "New"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["player"]["name"] == "New"


@pytest.mark.parametrize("name", ["Ärger", "äRGER"])
def test_new_stand_in_with_a_taken_name_is_refused(
    admin_client, db: Session, night: Night, name: str
):
    db.add(Player(name="Ärger"))
    db.commit()
    response = admin_client.post(
        "/api/stand-ins",
        json={
            "team_id": night.teams[Region.EU][0].id,
            "new_player_name": name,
            "starts_at": EU_START.isoformat(),
        },
    )
    assert response.status_code == 409
    assert "called Ärger" in response.json()["detail"]
