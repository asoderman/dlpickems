"""Automated admin process: events, match candidates, accounts and rosters.

``data/private_lobbies.json`` holds real deadlock-api responses for Cloud9 and
YFP: Night Shift #67 (Dec 2, 2026) and the scrims on the two days before it.
"""

import importlib.util
import json
from collections.abc import Generator
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dl_fantasy.app import app
from dl_fantasy.db import get_db
from dl_fantasy.models import (
    Base,
    Match,
    MatchCandidate,
    MatchParticipant,
    Player,
    PlayerAccount,
    PlayerMatchStats,
    Region,
    ReviewItem,
    ReviewKind,
    ReviewStatus,
    RosterChange,
    StandIn,
    SyncRun,
    Team,
    TeamDetails,
    Tournament,
    TournamentEvent,
    UserRole,
)
from dl_fantasy.services import accounts, deadlock_api, heroes, rosters
from dl_fantasy.services.sync import candidates, runner, schedule, suggestions

LOBBIES = json.loads(
    (Path(__file__).parent / "data" / "private_lobbies.json").read_text()
)
EVENT_MATCHES = [147754097, 147787526, 147812257]
CLOUD9 = {
    "JonJon": 244109796,
    "League": 1477660209,
    "Saiah": 25821887,
    "Zeno": 1730032433,
}
YFP = {
    "Braeden": 225764206,
    "Goober": 1285605078,
    "Lefaa": 114943410,
    "Calculator": 296965803,
}
C9_LOMEIN = 1871021649
NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)


@pytest.fixture()
def db(engine: Engine, monkeypatch, tmp_path) -> Generator[Session]:
    """A database with both teams, and no way to reach the network."""

    def no_network(*_args, **_kwargs):
        raise AssertionError("test tried to use the network")

    monkeypatch.setattr(deadlock_api.httpx2, "Client", no_network)
    monkeypatch.setattr(deadlock_api, "SEED_MATCHES_DIR", tmp_path)
    Base.metadata.create_all(bind=engine)
    with Session(engine, autoflush=False) as session:
        for name, roster in (("Cloud9", CLOUD9), ("YFP", YFP)):
            team = Team(name=name)
            session.add(team)
            session.flush()
            session.add(TeamDetails(team_id=team.id, region=Region.NA))
            for player_name, account_id in roster.items():
                player = Player(name=player_name, team_id=team.id)
                session.add(player)
                session.flush()
                accounts.link_account(session, player, account_id)
        schedule.ensure_schedules(session)
        yield session
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def admin_client(db: Session, sign_in) -> Generator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    yield sign_in(db, UserRole.ADMIN)
    app.dependency_overrides.clear()


@pytest.fixture()
def night(db: Session) -> TournamentEvent:
    """Night Shift #67 with every saved lobby already fetched."""
    row = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))
    candidates.store_lobbies(db, LOBBIES)
    db.commit()
    return row


def _player(db: Session, name: str) -> Player:
    player = db.scalar(select(Player).where(Player.name == name))
    assert player is not None
    return player


def _team(db: Session, name: str) -> Team:
    team = db.scalar(select(Team).where(Team.name == name))
    assert team is not None
    return team


def _states(db: Session, row: TournamentEvent) -> dict[int, str]:
    return {
        r.candidate.valve_match_id: r.state for r in candidates.review_event(db, row)
    }


def _lobby(match_id: int, start: datetime, side0, side1, winner=0) -> dict[str, Any]:
    return {
        "match_id": match_id,
        "start_time": start.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_s": 1800,
        "winning_team": f"Team{winner}",
        "players": [
            {
                "account_id": account_id,
                "team": f"Team{side}",
                "hero_id": hero,
                "kills": 1,
                "deaths": 2,
                "assists": 3,
                "final_stats": {"net_worth": 1000},
            }
            for side, ids in enumerate((side0, side1))
            for hero, account_id in enumerate(ids, start=1 + side * 6)
        ],
    }


def _new_team(db: Session, name: str, first_account: int, region=Region.NA):
    team = Team(name=name)
    db.add(team)
    db.flush()
    db.add(TeamDetails(team_id=team.id, region=region))
    ids = list(range(first_account, first_account + 6))
    for account_id in ids:
        player = Player(name=f"{name}{account_id}", team_id=team.id)
        db.add(player)
        db.flush()
        accounts.link_account(db, player, account_id)
    return team, ids


# --- Events and schedules ---


def test_upcoming_events_follow_the_weekly_schedule(db: Session):
    created = schedule.ensure_upcoming(db, datetime(2026, 12, 26, tzinfo=UTC))

    events = db.scalars(
        select(TournamentEvent).order_by(TournamentEvent.starts_at)
    ).all()
    assert created == len(events) == 6
    assert [(e.region, e.series_number, e.starts_at) for e in events[:3]] == [
        (Region.EU, 70, datetime(2027, 1, 6, 21, tzinfo=UTC)),
        (Region.NA, 70, datetime(2027, 1, 7, 0, tzinfo=UTC)),
        (Region.APAC, 8, datetime(2027, 1, 8, 9, tzinfo=UTC)),
    ]
    assert events[0].tournament.name == "Deadlock Night Shift #70 - Europe"
    assert schedule.ensure_upcoming(db, datetime(2026, 12, 26, tzinfo=UTC)) == 0


def test_windows_keep_eastern_time_across_the_clock_change(db: Session):
    row = schedule.get_schedule(db, Region.EU)

    assert schedule.window(row, date(2027, 3, 10))[0].hour == 21  # EST
    assert schedule.window(row, date(2027, 3, 17))[0].hour == 20  # EDT


def test_create_event_reuses_a_tournament_with_the_same_name(db: Session):
    existing = Tournament(
        name="Deadlock Night Shift #67 - North America", region=Region.NA
    )
    db.add(existing)
    db.flush()

    row = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))

    assert row.tournament_id == existing.id
    with pytest.raises(schedule.ScheduleError):
        schedule.create_event(db, Region.NA, 67, date(2026, 12, 9))


def test_skip_week_moves_later_events_too(db: Session):
    now = datetime(2027, 2, 20, tzinfo=UTC)
    na = schedule.get_schedule(db, Region.NA)
    na.next_date, na.next_number = date(2027, 3, 3), 78
    schedule.ensure_upcoming(db, now)
    events = db.scalars(
        select(TournamentEvent)
        .where(TournamentEvent.region == Region.NA)
        .order_by(TournamentEvent.starts_at)
    ).all()
    next_date = na.next_date

    schedule.skip_week(db, events[0], now)

    # #78 goes from Mar 3 to Mar 10, and #79 to Mar 17, after clocks change:
    # both still start at 7pm Eastern.
    assert [(e.series_number, e.starts_at) for e in events[:2]] == [
        (78, datetime(2027, 3, 11, 0, tzinfo=UTC)),
        (79, datetime(2027, 3, 17, 23, tzinfo=UTC)),
    ]
    assert na.next_date == next_date + timedelta(days=7)
    with pytest.raises(schedule.ScheduleError):
        schedule.skip_week(db, events[0], datetime(2027, 3, 12, tzinfo=UTC))


def test_tournaments_offer_the_missing_week_before(
    admin_client: TestClient, db: Session
):
    berlin = schedule.get_schedule(db, Region.EU)
    berlin.timezone, berlin.start_time = "Europe/Berlin", "21:00"
    # Renamed, so only its number tells that it was added.
    kept = schedule.create_event(db, Region.EU, 68, date(2027, 3, 24))
    kept.tournament.name = "Holiday Shift"
    _ = schedule.create_event(db, Region.EU, 69, date(2027, 3, 31))
    _ = schedule.create_event(db, Region.APAC, 1, date(2027, 3, 31))
    db.commit()
    cup = {"name": "Cup #3", "region": "EU", "starts_at": "2027-04-10T19:00:00Z"}
    assert admin_client.post("/api/tournaments", json=cup).status_code == 201

    def missing() -> dict[str, Any]:
        rows = admin_client.get("/api/tournaments").json()
        return {
            row["name"]: row["missing_before"] for row in rows if row["missing_before"]
        }

    # Nothing before #69, the first APAC one, or a cup outside the series.
    before = missing()
    assert list(before) == ["Holiday Shift"]
    assert before["Holiday Shift"]["number"] == 67

    db.delete(kept.tournament)
    db.commit()
    before = missing()["Deadlock Night Shift #69 - Europe"]
    assert before["name"] == "Deadlock Night Shift #68 - Europe"
    # Still 9pm in Berlin, where the clocks changed in between.
    assert datetime.fromisoformat(before["starts_at"]) == datetime(
        2027, 3, 24, 20, tzinfo=UTC
    )


def test_renumbering_an_event_shifts_later_ones(db: Session):
    now = datetime(2026, 12, 26, tzinfo=UTC)
    schedule.ensure_upcoming(db, now)
    first = db.scalar(select(TournamentEvent).where(TournamentEvent.region == "EU"))
    assert first is not None

    schedule.renumber(db, first, 71, now)

    numbers = db.scalars(
        select(TournamentEvent.series_number)
        .where(TournamentEvent.region == Region.EU)
        .order_by(TournamentEvent.starts_at)
    ).all()
    assert numbers == [71, 72]
    assert first.tournament.name == "Deadlock Night Shift #71 - Europe"
    assert schedule.get_schedule(db, Region.EU).next_number == 73


def test_schedule_edit_moves_upcoming_events(admin_client: TestClient, db: Session):
    schedule.ensure_upcoming(db, datetime.now(UTC))
    na = schedule.get_schedule(db, Region.NA)
    upcoming = schedule.create_event(
        db, Region.NA, 999, datetime.now(UTC).date() + timedelta(days=10)
    )
    before = upcoming.starts_at
    db.commit()

    response = admin_client.patch(
        "/api/review/schedules/NA", json={"start_time": "20:00"}
    )

    assert response.status_code == 200
    db.refresh(upcoming)
    assert upcoming.starts_at - before == timedelta(hours=1)
    assert na.start_time == "20:00"
    bad = admin_client.patch("/api/review/schedules/NA", json={"timezone": "Mars/Base"})
    assert bad.status_code == 422


def test_deadfrag_links_must_point_to_deadfrag(admin_client: TestClient, db: Session):
    team_id = _team(db, "YFP").id
    good = "https://www.deadfrag.com/teams/yfp"

    ok = admin_client.patch(
        f"/api/teams/{team_id}/details", json={"region": "NA", "deadfrag_url": good}
    )
    assert ok.json() == {"region": "NA", "deadfrag_url": good}
    for bad in (
        "javascript:alert(1)",
        "https://evil.example/www.deadfrag.com",
        "https://evil.example\\@www.deadfrag.com",
        "https://user@www.deadfrag.com",
        "https://www.deadfrag.com/\nteams",
    ):
        response = admin_client.patch(
            f"/api/teams/{team_id}/details", json={"deadfrag_url": bad}
        )
        assert response.status_code == 422


# --- Match candidates ---


def test_replay_of_night_shift_67_excludes_scrims(db: Session, night: TournamentEvent):
    assert len(LOBBIES) > len(EVENT_MATCHES)  # the scrims are in the data

    states = _states(db, night)

    assert list(states) == EVENT_MATCHES
    # YFP's first opponent isn't in the database.
    assert states == {
        147754097: "needs_linking",
        147787526: "ready",
        147812257: "ready",
    }


def test_window_edges(db: Session, night: TournamentEvent):
    ids = (list(CLOUD9.values()), list(YFP.values()))
    start, end = night.starts_at, night.ends_at
    candidates.store_lobbies(
        db,
        [
            _lobby(1, start - timedelta(seconds=1), *ids),
            _lobby(2, start, *ids),
            _lobby(3, end, *ids),
            _lobby(4, end + timedelta(seconds=1), *ids),
        ],
    )

    states = _states(db, night)

    assert {1, 4}.isdisjoint(states) and {2, 3} <= states.keys()


def test_overlapping_regions_are_separated_by_team_region(db: Session):
    eu = schedule.create_event(db, Region.EU, 67, date(2026, 12, 2))
    na = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))
    _, first = _new_team(db, "EuA", 100, Region.EU)
    _, second = _new_team(db, "EuB", 200, Region.EU)
    # 7:30pm Eastern is inside both windows.
    start = datetime(2026, 12, 3, 0, 30, tzinfo=UTC)
    candidates.store_lobbies(
        db,
        [
            _lobby(1, start, first, second),
            _lobby(2, start, list(CLOUD9.values()), list(YFP.values())),
        ],
    )

    assert _states(db, eu) == {1: "ready"}
    assert _states(db, na) == {2: "ready"}


def test_flags_games_that_do_not_fit_a_bracket(db: Session):
    row = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))
    _, a = _new_team(db, "A", 100)
    _, b = _new_team(db, "B", 200)
    _, c = _new_team(db, "C", 300)
    start = datetime(2026, 12, 3, 0, 5, tzinfo=UTC)
    hour = timedelta(hours=1)
    candidates.store_lobbies(
        db,
        [
            _lobby(1, start, a, b, winner=0),
            _lobby(2, start + hour, a, c, winner=0),
            _lobby(3, start + 2 * hour, b, c, winner=0),  # both already lost
            _lobby(4, start + 2 * hour + hour / 6, a, c, winner=0),  # overlaps 3
        ],
    )

    reviews = {r.candidate.valve_match_id: r for r in candidates.review_event(db, row)}

    assert [reviews[i].state for i in (1, 2, 3, 4)] == [
        "ready",
        "ready",
        "check",
        "check",
    ]
    assert "B had already lost a series" in reviews[3].notes
    assert any("Overlaps match 3" in note for note in reviews[4].notes)
    assert reviews[2].series == reviews[4].series != reviews[1].series


def test_approve_imports_and_reject_is_remembered(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    response = admin_client.post(
        f"/api/review/events/{night.id}/approve",
        json={"match_ids": [147787526], "reject_ids": [147812257]},
    )

    assert response.status_code == 200
    states = {c["valve_match_id"]: c["state"] for c in response.json()["candidates"]}
    assert states[147787526] == "imported"
    assert states[147812257] == "rejected"
    match = db.scalar(select(Match))
    assert match is not None and match.tournament_id == night.tournament_id
    assert len(match.participants) == 12
    assert match.unmatched_accounts == 4
    # Fetching the same lobbies again changes nothing.
    assert candidates.store_lobbies(db, LOBBIES).new == 0
    assert _states(db, night)[147812257] == "rejected"

    restored = admin_client.post(
        f"/api/review/events/{night.id}/candidates/147812257/restore"
    )
    assert restored.status_code == 204
    assert _states(db, night)[147812257] == "ready"


def test_approve_is_all_or_nothing(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    response = admin_client.post(
        f"/api/review/events/{night.id}/approve",
        json={"match_ids": [147787526, 147754097], "reject_ids": [147812257]},
    )

    assert response.status_code == 400
    assert "could not determine team" in response.json()["detail"]
    assert db.scalar(select(func.count(Match.id))) == 0
    assert _states(db, night)[147812257] == "ready"


def test_scrims_cannot_be_approved_for_an_event(
    admin_client: TestClient, night: TournamentEvent
):
    scrim = next(m["match_id"] for m in LOBBIES if m["match_id"] not in EVENT_MATCHES)

    response = admin_client.post(
        f"/api/review/events/{night.id}/approve", json={"match_ids": [scrim]}
    )

    assert response.status_code == 400


# --- Importing and matching accounts ---


def _import(db: Session, match_id: int = 147787526) -> Match:
    data = next(m for m in LOBBIES if m["match_id"] == match_id)
    match = deadlock_api.import_match_data(db, match_id, data)
    db.commit()
    return match


def test_import_uses_the_majority_team_with_a_stand_in(db: Session):
    _player(db, "Calculator").team_id = _team(db, "Cloud9").id
    db.commit()

    match = _import(db)

    assert {match.team1_id, match.team2_id} == {
        _team(db, "Cloud9").id,
        _team(db, "YFP").id,
    }


def test_linking_an_account_fills_in_past_matches(
    admin_client: TestClient, db: Session
):
    match = _import(db)
    player = Player(name="Lomein", team_id=_team(db, "Cloud9").id)
    db.add(player)
    db.flush()
    accounts.link_account(db, player, 1164034146)  # their other account
    db.commit()

    response = admin_client.post(
        f"/api/players/{player.id}/accounts", json={"account_id": C9_LOMEIN}
    )

    assert response.json() == {"account_ids": [1164034146, C9_LOMEIN]}
    row = db.scalar(
        select(PlayerMatchStats).where(PlayerMatchStats.player_id == player.id)
    )
    source = next(p for p in match.participants if p.account_id == C9_LOMEIN)
    assert row is not None and row.net_worth == source.net_worth > 0
    taken = admin_client.post(
        f"/api/players/{_player(db, 'Zeno').id}/accounts",
        json={"account_id": C9_LOMEIN},
    )
    assert taken.status_code == 409

    admin_client.delete(f"/api/players/{player.id}/accounts/{C9_LOMEIN}")
    db.expire_all()
    assert (
        db.scalar(
            select(PlayerMatchStats).where(PlayerMatchStats.player_id == player.id)
        )
        is None
    )


def test_assign_for_this_match_only(admin_client: TestClient, db: Session):
    first, second = _import(db), _import(db, 147812257)
    player = Player(name="Standin")
    db.add(player)
    db.commit()

    response = admin_client.put(
        f"/api/matches/{first.id}/participants/{C9_LOMEIN}",
        json={"player_id": player.id},
    )

    assert response.status_code == 200
    picked = next(
        p for p in response.json()["participants"] if p["account_id"] == C9_LOMEIN
    )
    assert picked["player_name"] == "Standin" and picked["manual"]
    db.expire_all()
    assert second.unmatched_accounts == 4 and first.unmatched_accounts == 3
    # Re-importing keeps the choice.
    _import(db)
    db.expire_all()
    assert first.unmatched_accounts == 3

    admin_client.put(
        f"/api/matches/{first.id}/participants/{C9_LOMEIN}", json={"player_id": None}
    )
    db.expire_all()
    assert first.unmatched_accounts == 4


def test_one_player_on_two_accounts_in_a_match_counts_once(db: Session):
    player = _player(db, "Zeno")
    accounts.link_account(db, player, C9_LOMEIN)

    match = _import(db)

    rows = [p.account_id for p in match.participants if p.player_id == player.id]
    assert rows == [CLOUD9["Zeno"]]


def test_candidate_choice_carries_into_the_import(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    player = Player(name="Standin")
    db.add(player)
    db.commit()
    url = f"/api/review/candidates/147787526/accounts/{C9_LOMEIN}"
    assert admin_client.put(url, json={"player_id": player.id}).status_code == 204

    detail = admin_client.get(f"/api/review/events/{night.id}").json()
    candidate = next(
        c for c in detail["candidates"] if c["valve_match_id"] == 147787526
    )
    row = next(
        p
        for side in candidate["sides"]
        for p in side["participants"]
        if p["account_id"] == C9_LOMEIN
    )
    assert row["player_name"] == "Standin" and row["hero"]

    admin_client.post(
        f"/api/review/events/{night.id}/approve", json={"match_ids": [147787526]}
    )
    saved = db.scalar(
        select(MatchParticipant).where(MatchParticipant.account_id == C9_LOMEIN)
    )
    assert saved is not None and saved.player_id == player.id and saved.manual


# --- Suggestions ---


def test_account_suggestions_rank_by_games_and_name(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    lomein = Player(name="Lomein", team_id=_team(db, "Cloud9").id)
    db.add(lomein)
    db.flush()
    found = suggestions.find(db, NOW)
    suggestions.store(db, ReviewKind.ACCOUNT, found, {C9_LOMEIN: "C9 Lomein"})
    db.commit()

    listed = admin_client.get("/api/review/suggestions").json()
    item = next(s for s in listed if s["account_id"] == C9_LOMEIN)
    assert item["player_name"] == "Lomein" and item["team_name"] == "Cloud9"
    assert [s["games"] for s in listed] == sorted(
        (s["games"] for s in listed), reverse=True
    )
    assert not {s["account_id"] for s in listed} & {*CLOUD9.values(), *YFP.values()}

    url = f"/api/review/suggestions/{item['id']}/approve"
    assert admin_client.post(url, json={}).status_code == 400
    assert admin_client.post(url, json={"player_id": lomein.id}).status_code == 204
    assert (
        db.scalar(
            select(PlayerAccount.player_id).where(PlayerAccount.account_id == C9_LOMEIN)
        )
        == lomein.id
    )

    other = next(s for s in listed if s["account_id"] != C9_LOMEIN)
    admin_client.post(f"/api/review/suggestions/{other['id']}/reject")
    suggestions.store(db, ReviewKind.ACCOUNT, suggestions.find(db, NOW), {})
    left = {s["account_id"] for s in admin_client.get("/api/review/suggestions").json()}
    assert not left & {C9_LOMEIN, other["account_id"]}


def test_approve_account_as_a_new_player(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    suggestions.store(db, ReviewKind.ACCOUNT, suggestions.find(db, NOW), {})
    db.commit()
    item = db.scalar(select(ReviewItem).where(ReviewItem.key == f"account:{C9_LOMEIN}"))
    assert item is not None

    admin_client.post(
        f"/api/review/suggestions/{item.id}/approve", json={"new_player_name": "Lomein"}
    )

    player = _player(db, "Lomein")
    assert (player.team_id, player.account_id) == (_team(db, "Cloud9").id, C9_LOMEIN)


@pytest.mark.parametrize(
    ("steam", "player", "similar"),
    [
        ("C9 Lomein", "Lomein", True),
        ("YFP Calc", "Calculator", True),
        ("LongSwordUser007", "AVG", False),
        ("***", "Zeno", False),
    ],
)
def test_name_similarity(steam: str, player: str, similar: bool):
    score = suggestions.name_similarity(steam, player)
    assert (score >= suggestions.SIMILAR_NAME) is similar


def test_roster_move_is_suggested_and_dated(admin_client: TestClient, db: Session):
    """A player joins YFP; matches from before the move keep them on Cloud9."""
    cloud9, yfp = list(CLOUD9.values()), list(YFP.values())
    zeno = CLOUD9["Zeno"]
    others = [i for i in cloud9 if i != zeno]
    day = timedelta(days=1)
    start = datetime(2026, 12, 1, 1, tzinfo=UTC)
    candidates.store_lobbies(
        db,
        [
            _lobby(1, start, cloud9, yfp),
            _lobby(2, start + day, others, [*yfp, zeno]),
        ],
    )
    assert not _roster_items(db)  # one day could be a stand-in

    candidates.store_lobbies(db, [_lobby(3, start + 2 * day, others, [*yfp, zeno])])
    suggestions.store(db, ReviewKind.ROSTER, suggestions.find(db, NOW), {})
    db.commit()
    listed = admin_client.get("/api/review/suggestions").json()
    (item,) = [s for s in listed if s["kind"] == "roster"]
    assert (item["player_name"], item["team_name"], item["to_team_name"]) == (
        "Zeno",
        "Cloud9",
        "YFP",
    )

    approve = admin_client.post(
        f"/api/review/suggestions/{item['id']}/approve", json={}
    )
    assert approve.status_code == 204
    player = _player(db, "Zeno")
    history = rosters.TeamHistory(db)
    assert history(player, start) == _team(db, "Cloud9").id
    assert history(player, start + 2 * day) == player.team_id == _team(db, "YFP").id
    assert not _roster_items(db)


def _roster_items(db: Session) -> list[dict[str, Any]]:
    return [
        payload
        for kind, payload in suggestions.find(db, NOW).values()
        if kind is ReviewKind.ROSTER
    ]


def test_roster_drop_needs_three_days_away(db: Session):
    cloud9, yfp = list(CLOUD9.values()), list(YFP.values())
    others = cloud9[:3]
    day = timedelta(days=1)
    start = datetime(2026, 11, 28, 1, tzinfo=UTC)
    lobbies = [_lobby(1, start, cloud9, yfp)] + [
        _lobby(1 + n, start + n * day, others, yfp) for n in (1, 2, 3)
    ]
    candidates.store_lobbies(db, lobbies[:3])
    assert not _roster_items(db)

    candidates.store_lobbies(db, lobbies)

    (item,) = _roster_items(db)
    assert item["to_team_id"] is None
    assert item["player_id"] == _player(db, "Zeno").id


def test_recorded_stand_ins_are_not_suggested_as_moves(db: Session):
    """Neither the one who plays elsewhere, nor the one who stays away."""
    cloud9, yfp = list(CLOUD9.values()), list(YFP.values())
    zeno, player = CLOUD9["Zeno"], _player(db, "Zeno")
    others = [i for i in cloud9 if i != zeno]
    day = timedelta(days=1)
    start = datetime(2026, 11, 28, 1, tzinfo=UTC)
    candidates.store_lobbies(
        db,
        [_lobby(1, start, cloud9, yfp)]
        + [_lobby(1 + n, start + n * day, others, [*yfp, zeno]) for n in (1, 2, 3)],
    )
    assert _roster_items(db)[0]["to_team_id"] == _team(db, "YFP").id

    standing_in = StandIn(
        team_id=_team(db, "YFP").id, player_id=player.id, starts_at=start + day
    )
    db.add(standing_in)
    db.flush()
    # Three days without them still look like they left Cloud9.
    assert [item["to_team_id"] for item in _roster_items(db)] == [None]

    db.add(StandIn(team_id=player.team_id, absent_id=player.id, starts_at=start + day))
    db.flush()
    assert not _roster_items(db)


def test_team_history_ignores_first_assignment(db: Session):
    """A player added today was already on their team for last week's matches."""
    player = Player(name="New")
    db.add(player)
    db.flush()
    team = _team(db, "YFP")
    rosters.change_team(db, player, team.id)

    assert rosters.TeamHistory(db)(player, NOW - timedelta(days=30)) == team.id
    assert db.scalar(select(func.count(RosterChange.id))) == 1


# --- Runner ---


@pytest.fixture()
def fake_api(monkeypatch, tmp_path):
    calls: list[tuple[datetime, datetime]] = []

    def lobbies(_ids, start, end):
        calls.append((start, end))
        return [
            deepcopy(m)
            for m in LOBBIES
            if start <= deadlock_api.parse_start_time(m["start_time"]) <= end
        ]

    monkeypatch.setattr(deadlock_api, "fetch_private_lobbies", lobbies)
    monkeypatch.setattr(deadlock_api, "fetch_steam_names", lambda ids: {})
    monkeypatch.setattr(deadlock_api, "fetch_hero_names", lambda: {1: "Infernus"})
    monkeypatch.setattr(heroes, "HEROES_FILE", tmp_path / "heroes.json")
    return calls


def test_sync_run_finds_event_matches(db: Session, fake_api):
    row = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))
    db.commit()

    result = runner.run(db, NOW)

    assert result.ok, result.message
    assert list(_states(db, row)) == EVENT_MATCHES
    assert db.scalar(select(func.count(MatchCandidate.id))) == len(LOBBIES)
    assert db.scalar(select(func.count(Match.id))) == 0  # nothing imports itself
    assert runner.run(db, NOW + timedelta(minutes=10)).ok
    assert db.scalar(select(func.count(MatchCandidate.id))) == len(LOBBIES)


def test_sync_searches_old_events_outside_its_history(db: Session, fake_api):
    row = schedule.create_event(db, Region.NA, 67, date(2026, 12, 2))
    db.commit()

    runner.run(db, NOW + timedelta(days=90))

    window = (row.starts_at, row.ends_at)
    assert window in fake_api
    assert list(_states(db, row)) == EVENT_MATCHES


def test_sync_is_due_during_events_and_otherwise_every_six_hours(db: Session, fake_api):
    quiet = datetime(2026, 12, 20, tzinfo=UTC)
    assert runner.is_due(db, quiet)
    runner.run(db, quiet)
    assert not runner.is_due(db, quiet + timedelta(hours=1))
    assert runner.is_due(db, quiet + timedelta(hours=6))

    row = schedule.create_event(db, Region.NA, 69, date(2026, 12, 19))
    assert runner.is_due(db, row.starts_at + timedelta(minutes=10))


def test_sync_failure_is_recorded(admin_client: TestClient, db: Session, monkeypatch):
    def fail(*_args):
        raise deadlock_api.DeadlockApiError("deadlock-api request failed: 500")

    monkeypatch.setattr(deadlock_api, "fetch_private_lobbies", fail)

    response = admin_client.post("/api/review/sync/matches")

    assert response.status_code == 502 and "500" in response.json()["detail"]
    body = admin_client.get("/api/review/sync").json()
    assert body["ok"] is False and "500" in body["message"]


@pytest.mark.parametrize(
    ("error", "empty"), [("No matches found", True), ("Not Found", False)]
)
def test_search_without_results_is_not_an_error(monkeypatch, error: str, empty: bool):
    real = httpx2.Client
    transport = httpx2.MockTransport(
        lambda _request: httpx2.Response(404, json={"status": 404, "error": error})
    )
    monkeypatch.setattr(
        deadlock_api.httpx2, "Client", lambda **kw: real(transport=transport, **kw)
    )

    def search():
        return deadlock_api.fetch_private_lobbies([1], NOW - timedelta(days=1), NOW)

    if empty:
        assert search() == []
    else:
        with pytest.raises(deadlock_api.DeadlockApiError):
            search()


def test_each_step_does_only_its_own_work(
    admin_client: TestClient, db: Session, fake_api
):
    def counts() -> dict[str, Any]:
        return {
            "events": db.scalar(select(func.count(TournamentEvent.id))),
            "lobbies": db.scalar(select(func.count(MatchCandidate.id))),
            "kinds": set(db.scalars(select(ReviewItem.kind))),
        }

    def step(name: str) -> str:
        response = admin_client.post(f"/api/review/sync/{name}")
        assert response.status_code == 200, response.text
        return response.json()["message"]

    # Dates in the fixture are fixed, so search and suggest at a fixed time.
    before = counts()
    assert "No private matches" in step("accounts")
    assert "No private matches" in step("rosters")
    assert fake_api == [] and counts() == before

    assert runner.find_matches(db, NOW).ok
    found = {**before, "lobbies": len(LOBBIES)}
    assert counts() == found

    # A stale roster suggestion must survive refreshing the accounts.
    db.add(ReviewItem(kind=ReviewKind.ROSTER, key="roster:stale", payload={}))
    db.commit()
    runner.suggest(db, ReviewKind.ACCOUNT, NOW)
    assert counts() == {**found, "kinds": {ReviewKind.ACCOUNT, ReviewKind.ROSTER}}
    runner.suggest(db, ReviewKind.ROSTER, NOW)
    assert counts() == {**found, "kinds": {ReviewKind.ACCOUNT}}

    searches = len(fake_api)
    runner.create_events(db, datetime(2027, 1, 1, tzinfo=UTC))
    assert counts()["events"] > before["events"]
    assert len(fake_api) == searches
    assert db.scalar(select(func.count(SyncRun.id))) == 1  # only the search


def test_suggestions_survive_a_steam_name_failure(
    admin_client: TestClient, db: Session, night: TournamentEvent, monkeypatch
):
    def fail(_ids):
        raise deadlock_api.DeadlockApiError("deadlock-api request failed: 500")

    monkeypatch.setattr(deadlock_api, "fetch_steam_names", fail)
    found = suggestions.find(db, NOW)
    monkeypatch.setattr(suggestions, "find", lambda *_args: found)
    suggestions.store(db, ReviewKind.ACCOUNT, found, {C9_LOMEIN: "C9 Lomein"})
    db.commit()
    before = admin_client.get("/api/review/suggestions").json()

    response = admin_client.post("/api/review/sync/accounts")
    assert "names could not be loaded" in response.json()["message"]
    assert admin_client.get("/api/review/suggestions").json() == before


# --- Fixes from review ---


def _na_event(db: Session, number: int, day: date) -> TournamentEvent:
    return schedule.create_event(db, Region.NA, number, day)


def test_team_since_corrects_past_matches(admin_client: TestClient, db: Session):
    """A wrong team blocks an import until it is corrected from an earlier date."""
    third = Team(name="Third")
    db.add(third)
    db.commit()
    moved = [_player(db, name) for name in ("Zeno", "Saiah")]
    for player in moved:
        rosters.change_team(
            db, player, third.id, effective_at=datetime(2026, 11, 1, tzinfo=UTC)
        )
    db.commit()
    with pytest.raises(deadlock_api.MatchImportError):
        _import(db)
    db.rollback()
    cloud9 = _team(db, "Cloud9").id

    for player in moved:
        url = f"/api/players/{player.id}"
        # An ordinary move only counts from now on.
        assert admin_client.patch(url, json={"team_id": cloud9}).status_code == 200
        assert rosters.TeamHistory(db)(player, NOW) != cloud9
        # The date also works once the team itself is already right.
        fix = admin_client.patch(url, json={"team_since": "2026-10-01T00:00:00Z"})
        assert fix.status_code == 200 and fix.json()["team_id"] == cloud9
        assert rosters.TeamHistory(db)(player, NOW) == cloud9

    assert cloud9 in (_import(db).team1_id, _import(db).team2_id)
    url = f"/api/players/{moved[0].id}"
    late = admin_client.patch(url, json={"team_since": "2099-01-01T00:00:00Z"})
    assert late.status_code == 400


def test_change_team_keeps_history_before_the_date(db: Session):
    player = _player(db, "Zeno")
    cloud9, yfp = _team(db, "Cloud9").id, _team(db, "YFP").id
    day = timedelta(days=1)
    rosters.change_team(db, player, yfp, effective_at=NOW)
    rosters.change_team(db, player, None, effective_at=NOW + 5 * day)
    rosters.change_team(db, player, cloud9, effective_at=NOW + 2 * day)

    history = rosters.TeamHistory(db)
    assert [history(player, NOW + n * day) for n in (-1, 1, 3, 9)] == [
        cloud9,
        yfp,
        cloud9,
        cloud9,
    ]


def test_outdated_roster_suggestion_is_refused(admin_client: TestClient, db: Session):
    cloud9, yfp = _team(db, "Cloud9").id, _team(db, "YFP").id
    player = _player(db, "Zeno")

    def suggest() -> str:
        item = ReviewItem(
            kind=ReviewKind.ROSTER,
            key="roster:x",
            payload={
                "player_id": player.id,
                "from_team_id": cloud9,
                "to_team_id": None,
                "effective_at": (NOW - timedelta(days=2)).isoformat(),
                "reason": "",
            },
        )
        db.add(item)
        db.commit()
        return f"/api/review/suggestions/{item.id}/approve"

    url = suggest()
    rosters.change_team(db, player, yfp)
    assert admin_client.post(url, json={}).status_code == 409
    assert player.team_id == yfp
    assert admin_client.get("/api/review/suggestions").json() == []

    # Back on the old team since then: the suggestion is still out of date.
    rosters.change_team(db, player, cloud9)
    assert admin_client.post(suggest(), json={}).status_code == 409
    assert player.team_id == cloud9


def test_match_removed_from_the_tournament_is_not_ready_again(
    admin_client: TestClient, db: Session, night: TournamentEvent
):
    approve = f"/api/review/events/{night.id}/approve"
    admin_client.post(approve, json={"match_ids": [147787526]})
    match = db.scalars(select(Match)).one()
    admin_client.delete(f"/api/tournaments/{night.tournament_id}/matches/{match.id}")

    db.expire_all()
    assert _states(db, night)[147787526] == "removed"
    player = Player(name="Standin")
    db.add(player)
    db.commit()
    assign = admin_client.put(
        f"/api/review/candidates/147787526/accounts/{C9_LOMEIN}",
        json={"player_id": player.id},
    )
    assert assign.status_code == 204
    admin_client.post(approve, json={"match_ids": [147787526]})
    db.expire_all()
    assert _states(db, night)[147787526] == "imported"


def test_rejecting_in_one_event_keeps_the_match_in_another(
    admin_client: TestClient, db: Session
):
    for details in db.scalars(select(TeamDetails)):
        details.region = None
    eu = schedule.create_event(db, Region.EU, 67, date(2026, 12, 2))
    na = _na_event(db, 67, date(2026, 12, 2))
    eu.ends_at = na.ends_at
    candidates.store_lobbies(db, LOBBIES)
    db.commit()
    assert _states(db, eu)[147787526] == _states(db, na)[147787526] == "check"

    for row in (eu, eu, na):  # rejecting twice is harmless
        admin_client.post(
            f"/api/review/events/{row.id}/approve", json={"reject_ids": [147787526]}
        )
        assert _states(db, eu)[147787526] == "rejected"
        assert _states(db, na)[147787526] == ("rejected" if row is na else "check")

    admin_client.post(f"/api/review/events/{na.id}/candidates/147787526/restore")
    assert _states(db, eu)[147787526] == "rejected"
    admin_client.post(
        f"/api/review/events/{na.id}/approve", json={"match_ids": [147787526]}
    )
    assert _states(db, na)[147787526] == "imported"
    assert 147787526 not in _states(db, eu)


def test_player_picked_on_two_accounts_uses_the_newest_pick(db: Session):
    data = next(m for m in LOBBIES if m["match_id"] == 147787526)
    unknown = [
        aid
        for aid in deadlock_api.extract_sides(data)
        if aid not in {*CLOUD9.values(), *YFP.values()}
    ]
    player = Player(name="Standin")
    db.add(player)
    db.flush()
    match = _import(db)
    accounts.assign_participant(db, match, unknown[0], player)

    deadlock_api.import_match_data(db, 147787526, data, {unknown[1]: player.id})
    db.commit()

    db.expire_all()
    rows = [p for p in match.participants if p.player_id == player.id]
    assert [row.account_id for row in rows] == [unknown[1]]
    assert [p.account_id for p in match.participants if p.manual] == [unknown[1]]


def test_unlinked_account_is_suggested_again(
    db: Session, night: TournamentEvent, fake_api
):
    def suggested() -> bool:
        runner.suggest(db, ReviewKind.ACCOUNT, NOW)
        item = db.scalar(
            select(ReviewItem).where(ReviewItem.key == f"account:{C9_LOMEIN}")
        )
        return item is not None and item.status is ReviewStatus.PENDING

    assert suggested()
    zeno = _player(db, "Zeno")
    accounts.link_account(db, zeno, C9_LOMEIN)
    assert not suggested()
    accounts.unlink_account(db, zeno, C9_LOMEIN)
    assert suggested()


def test_past_next_date_creates_nothing(admin_client: TestClient, db: Session):
    response = admin_client.patch(
        "/api/review/schedules/NA", json={"next_date": "2026-01-06"}
    )
    assert response.status_code == 400
    # A schedule can also fall behind on its own.
    na = schedule.get_schedule(db, Region.NA)
    na.next_date = date(2026, 1, 6)
    db.commit()

    message = runner.create_events(db, datetime(2026, 12, 26, tzinfo=UTC))

    assert "Skipped NA" in message and na.next_number == 70
    assert (
        db.scalar(
            select(func.count(TournamentEvent.id)).where(
                TournamentEvent.region == Region.NA
            )
        )
        == 0
    )


def test_hand_added_event_does_not_move_the_schedule(db: Session):
    now = datetime(2026, 12, 26, tzinfo=UTC)
    schedule.ensure_upcoming(db, now)
    na = schedule.get_schedule(db, Region.NA)
    before = (na.next_date, na.next_number)
    special = _na_event(db, 99, date(2027, 6, 2))

    schedule.skip_week(db, special, now)
    schedule.renumber(db, special, 5, now)

    assert (na.next_date, na.next_number) == before
    assert schedule.local_date(na, special) == date(2027, 6, 9)
    first = db.scalars(
        select(TournamentEvent).where(
            TournamentEvent.region == Region.NA, TournamentEvent.series_number == 70
        )
    ).one()
    schedule.skip_week(db, first, now)
    assert na.next_date == before[0] + timedelta(days=7)
    assert schedule.local_date(na, special) == date(2027, 6, 9)


def test_schedule_edit_keeps_times_set_by_hand(admin_client: TestClient, db: Session):
    today = datetime.now(UTC).date()
    edited = _na_event(db, 998, today + timedelta(days=10))
    plain = _na_event(db, 999, today + timedelta(days=17))
    edited.starts_at = edited.starts_at - timedelta(hours=2)
    db.commit()
    db.expire_all()
    before = (edited.starts_at, edited.ends_at)

    admin_client.patch("/api/review/schedules/NA", json={"duration_minutes": 360})

    db.expire_all()
    assert (edited.starts_at, edited.ends_at) == before
    assert plain.ends_at - plain.starts_at == timedelta(minutes=360)


def test_unreadable_lobbies_are_skipped(db: Session, fake_api, monkeypatch):
    good = deepcopy(LOBBIES[0])
    no_team, bad_winner, odd_side = (deepcopy(LOBBIES[n]) for n in (1, 2, 3))
    no_team["players"][0]["team"] = None
    bad_winner["winning_team"] = "Draw"
    odd_side["players"][0]["team"] = "Team7"
    broken = [{"match_id": 1}, {"match_id": 2, "start_time": "?"}]
    monkeypatch.setattr(
        deadlock_api,
        "fetch_private_lobbies",
        lambda *_args: [no_team, bad_winner, odd_side, *broken, good],
    )

    result = runner.find_matches(db, NOW)

    assert result.ok and "found: 1. Skipped 5" in result.message
    assert list(db.scalars(select(MatchCandidate.valve_match_id))) == [good["match_id"]]


@pytest.mark.parametrize("error", [deadlock_api.DeadlockApiError("x"), OSError("x")])
def test_hero_name_failure_does_not_fail_the_search(
    db: Session, fake_api, monkeypatch, error: Exception
):
    def fail():
        raise error

    monkeypatch.setattr(deadlock_api, "fetch_hero_names", fail)

    assert runner.run(db, NOW).ok
    assert db.scalar(select(func.count(MatchCandidate.id))) == len(LOBBIES)


def test_two_searches_at_once_both_succeed(own_engine, monkeypatch, fake_api, db):
    """The second saves after the first has stored the same lobbies."""
    with (
        Session(own_engine, autoflush=False) as first,
        Session(own_engine) as second,
    ):
        player = Player(name="Zeno")
        first.add(player)
        first.flush()
        accounts.link_account(first, player, CLOUD9["Zeno"])
        first.commit()
        store, raced = candidates.store_lobbies, []

        def racing(session, lobbies):
            if session is first and not raced:
                # What the insert reports when the other one commits first.
                raced.append(True)
                assert runner.find_matches(second, NOW).ok
                raise IntegrityError("insert", {}, Exception("UNIQUE"))
            return store(session, lobbies)

        monkeypatch.setattr(candidates, "store_lobbies", racing)
        result = runner.find_matches(first, NOW)

        assert result.ok and raced
        assert first.scalar(select(func.count(MatchCandidate.id))) == len(LOBBIES)


def test_reinserting_players_respects_later_moves(db: Session):
    path = Path(__file__).parents[2] / "scripts" / "insert_players.py"
    spec = importlib.util.spec_from_file_location("insert_players", path)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    cloud9, yfp = _team(db, "Cloud9"), _team(db, "YFP")
    zeno, saiah = _player(db, "Zeno"), _player(db, "Saiah")
    for player in (zeno, saiah):
        rosters.change_team(db, player, yfp.id)
    count = db.scalar(select(func.count(Player.id)))

    assert script.upsert_player(db, "Zeno", cloud9, CLOUD9["Zeno"]) is zeno
    assert script.upsert_player(db, "Saiah", cloud9, None) is saiah
    league = script.upsert_player(db, "League", cloud9, 4242)

    assert zeno.team_id == saiah.team_id == yfp.id
    assert db.scalar(select(func.count(Player.id))) == count
    assert league.account_id == 4242 and len(league.accounts) == 2


def test_delete_player_clears_saved_references(admin_client: TestClient, db: Session):
    match = _import(db)
    db.commit()
    row = match.participants[0]
    account_id, player_id = row.account_id, row.player_id
    assert player_id is not None
    row.manual = True
    candidate = MatchCandidate(
        valve_match_id=1,
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        data={},
        overrides={"5": player_id, "6": player_id + 1},
    )
    move = ReviewItem(
        kind=ReviewKind.ROSTER, key="roster:x", payload={"player_id": player_id}
    )
    db.add_all([candidate, move])
    db.commit()

    response = admin_client.delete(f"/api/players/{player_id}")

    assert response.status_code == 204
    db.expire_all()
    assert candidate.overrides == {"6": player_id + 1}
    assert db.scalar(select(ReviewItem).where(ReviewItem.key == "roster:x")) is None
    participants = admin_client.get(f"/api/matches/{match.id}").json()["participants"]
    freed = next(p for p in participants if p["account_id"] == account_id)
    assert (freed["player_id"], freed["manual"]) == (None, False)


def test_delete_match_then_its_team(admin_client: TestClient, db: Session):
    match = _import(db)
    db.commit()
    match_id, team_id = match.id, match.team1_id
    rejected = ReviewItem(
        kind=ReviewKind.ACCOUNT,
        key="account:1",
        payload={"account_id": 1, "team_id": team_id},
        status=ReviewStatus.REJECTED,
    )
    db.add(rejected)
    db.commit()

    blocked = admin_client.delete(f"/api/teams/{team_id}")
    assert blocked.status_code == 409
    assert "played matches" in blocked.json()["detail"]

    assert admin_client.delete(f"/api/matches/{match_id}").status_code == 204
    assert admin_client.delete(f"/api/teams/{team_id}").status_code == 204
    db.expire_all()
    assert all(p["team_id"] != team_id for p in admin_client.get("/api/players").json())
    assert rejected.status is ReviewStatus.REJECTED


def test_delete_tournament_removes_its_event(
    admin_client: TestClient, night: TournamentEvent
):
    assert (
        admin_client.delete(f"/api/tournaments/{night.tournament_id}").status_code
        == 204
    )
    assert admin_client.get("/api/review/events").json() == []


# --- Tournament times and participants ---


def test_backfill_a_tournament_from_its_date_and_teams(
    admin_client: TestClient, db: Session, fake_api
):
    ids = [_team(db, "Cloud9").id, _team(db, "YFP").id]
    created = admin_client.post(
        "/api/tournaments",
        json={
            "name": "Winter Cup",
            "region": "NA",
            "starts_at": "2026-12-03T00:00:00Z",
            "team_ids": ids,
        },
    )
    assert created.status_code == 201
    row = admin_client.get("/api/tournaments").json()[0]
    assert row["team_ids"] == ids
    assert row["starts_at"] == "2026-12-03T00:00:00Z"
    assert row["ends_at"] == "2026-12-03T05:00:00Z"

    # Long after the usual history, only the event's own window finds it.
    assert runner.find_matches(db, NOW + timedelta(days=200)).ok

    detail = admin_client.get(f"/api/review/events/{row['event_id']}").json()
    assert detail["series_number"] is None and detail["deadfrag_url"] is None
    assert detail["team_names"] == ["Cloud9", "YFP"]
    states = {c["valve_match_id"]: c["state"] for c in detail["candidates"]}
    assert states[147787526] == states[147812257] == "ready"
    done = admin_client.post(
        f"/api/review/events/{row['event_id']}/approve", json={"match_ids": [147787526]}
    )
    assert done.status_code == 200
    match = db.scalar(select(Match))
    assert match is not None and match.tournament_id == row["id"]


def test_participants_decide_which_matches_are_offered(
    admin_client: TestClient, db: Session
):
    night = _na_event(db, 67, date(2026, 12, 2))
    home, a = _new_team(db, "A", 100)
    # Another region doesn't matter once a team is listed.
    away, b = _new_team(db, "B", 200, Region.EU)
    _, c = _new_team(db, "C", 300)
    start, end = night.starts_at, night.ends_at
    hour = timedelta(hours=1)
    candidates.store_lobbies(
        db,
        [
            _lobby(1, start - 3 * hour, a, b),
            _lobby(2, start - hour, a, b),
            _lobby(3, start, a, b),
            _lobby(4, start + hour, a, c),
            _lobby(5, start + 2 * hour, a, range(900, 906)),
            _lobby(6, start + 3 * hour, c, range(910, 916)),
            _lobby(7, end + hour, a, b),
        ],
    )
    db.commit()

    url = f"/api/tournaments/{night.tournament_id}"
    response = admin_client.patch(url, json={"add_team_ids": [home.id, away.id]})

    assert response.status_code == 200
    assert _states(db, night) == {
        2: "check",
        3: "ready",
        5: "needs_linking",
        7: "check",
    }
    assert admin_client.patch(url, json={"add_team_ids": [999]}).status_code == 404
    assert (
        admin_client.patch(
            url, json={"remove_team_ids": [home.id, away.id]}
        ).status_code
        == 200
    )
    assert 4 in _states(db, night) and 2 not in _states(db, night)


def test_changes_that_need_another_search(
    admin_client: TestClient, db: Session, fake_api
):
    night = _na_event(db, 67, date(2026, 12, 2))
    db.commit()
    later = datetime.now(UTC) + timedelta(days=60)
    url = f"/api/tournaments/{night.tournament_id}"

    def due() -> bool:
        return night in runner._open_events(db, later)

    def search() -> None:
        assert runner.find_matches(db, later).ok
        assert not due()

    search()
    admin_client.patch(url, json={"add_team_ids": [_team(db, "Cloud9").id]})
    assert due()
    search()
    admin_client.patch(url, json={"starts_at": "2026-12-03T01:00:00Z"})
    assert due()
    search()
    accounts.link_account(db, _player(db, "Zeno"), C9_LOMEIN)
    linked = db.scalar(
        select(PlayerAccount).where(PlayerAccount.account_id == C9_LOMEIN)
    )
    assert linked is not None
    linked.created_at = later + timedelta(hours=1)
    db.commit()
    assert due()


def test_start_time_of_a_night_shift_added_by_name(
    admin_client: TestClient, db: Session
):
    name = "Deadlock Night Shift #50 - North America"
    body = {"name": name, "region": "NA", "starts_at": "2026-08-06T23:00:00Z"}
    assert admin_client.post("/api/tournaments", json=body).status_code == 201

    event_row = db.scalar(select(TournamentEvent))
    assert event_row is not None and event_row.series_number == 50


def test_start_time_needs_a_region(admin_client: TestClient):
    start = "2026-08-06T23:00:00Z"
    bad = admin_client.post(
        "/api/tournaments", json={"name": "Cup", "starts_at": start}
    )
    assert bad.status_code == 400
    assert admin_client.get("/api/tournaments").json() == []

    body = {"name": "Cup", "region": "NA", "starts_at": start}
    url = f"/api/tournaments/{admin_client.post('/api/tournaments', json=body).json()['id']}"
    assert admin_client.patch(url, json={"region": None}).status_code == 400
    assert admin_client.patch(url, json={"region": "EU"}).status_code == 200


def test_other_tournaments_do_not_follow_the_weekly_schedule(
    admin_client: TestClient, db: Session
):
    now = datetime(2027, 1, 1, tzinfo=UTC)
    schedule.ensure_upcoming(db, now)
    db.commit()
    start = datetime(2027, 1, 10, tzinfo=UTC)
    body = {"name": "Cup", "region": "NA", "starts_at": start.isoformat()}
    cup_id = admin_client.post("/api/tournaments", json=body).json()["id"]
    cup = db.scalar(
        select(TournamentEvent).where(TournamentEvent.tournament_id == cup_id)
    )
    first = db.scalar(
        select(TournamentEvent).where(
            TournamentEvent.region == Region.NA, TournamentEvent.series_number == 70
        )
    )
    assert cup is not None and first is not None

    schedule.skip_week(db, first, now)
    schedule.renumber(db, first, 80, now)

    assert cup.starts_at == start and cup.series_number is None
    with pytest.raises(schedule.ScheduleError):
        schedule.skip_week(db, cup, now)


def test_match_dates_name_their_timezone(admin_client: TestClient, db: Session):
    match = _import(db)
    db.commit()
    db.expire_all()

    listed = admin_client.get("/api/matches").json()[0]["date_played"]
    assert listed.endswith("Z")
    assert admin_client.get(f"/api/matches/{match.id}").json()["date_played"] == listed


# --- Fixes from the admin review ---


def test_scrim_before_an_event_does_not_affect_its_bracket(
    admin_client: TestClient, db: Session
):
    night = _na_event(db, 67, date(2026, 12, 2))
    (first, a), (second, b), (third, c) = (
        _new_team(db, name, start)
        for name, start in (("A", 100), ("B", 200), ("C", 300))
    )
    hour = timedelta(hours=1)
    candidates.store_lobbies(
        db,
        [_lobby(1, night.starts_at - hour, a, b), _lobby(2, night.starts_at, b, c)],
    )
    db.commit()
    admin_client.patch(
        f"/api/tournaments/{night.tournament_id}",
        json={"add_team_ids": [first.id, second.id, third.id]},
    )

    assert _states(db, night) == {1: "check", 2: "ready"}


def test_deleting_a_stand_in_returns_the_account_to_its_owner(
    admin_client: TestClient, db: Session
):
    match = _import(db)
    zeno, account = _player(db, "Zeno"), CLOUD9["Zeno"]
    before = {s.player_id: s.kills for s in match.player_match_stats}
    db.commit()
    sub = admin_client.post("/api/players", json={"name": "Sub"}).json()["id"]
    url = f"/api/matches/{match.id}/participants/{account}"
    assert admin_client.put(url, json={"player_id": sub}).status_code == 200

    assert admin_client.delete(f"/api/players/{sub}").status_code == 204

    db.expire_all()
    row = next(p for p in match.participants if p.account_id == account)
    assert (row.player_id, row.manual) == (zeno.id, False)
    assert {s.player_id: s.kills for s in match.player_match_stats} == before


def test_deleted_team_games_do_not_count_for_the_next_team(
    admin_client: TestClient, db: Session
):
    old, _ = _new_team(db, "Old", 400)
    moved, stayed = db.scalars(
        select(Player).where(Player.team_id == old.id).limit(2)
    ).all()
    cloud9 = _team(db, "Cloud9").id
    day = timedelta(days=1)
    rosters.change_team(db, moved, cloud9, effective_at=NOW + day)
    db.commit()

    assert admin_client.delete(f"/api/teams/{old.id}").status_code == 204
    db.expire_all()
    admin_client.patch(f"/api/players/{stayed.id}", json={"team_id": cloud9})

    history = rosters.TeamHistory(db)
    assert history(moved, NOW) is None and history(moved, NOW + 2 * day) == cloud9
    assert history(stayed, NOW) is None and stayed.team_id == cloud9
    # Correcting the date they joined keeps that.
    rosters.change_team(db, moved, cloud9, effective_at=NOW - day)
    history = rosters.TeamHistory(db)
    assert history(moved, NOW - 2 * day) is None and history(moved, NOW) == cloud9


def test_night_shift_region_cannot_change(admin_client: TestClient, db: Session):
    night = _na_event(db, 67, date(2026, 12, 2))
    db.commit()
    url = f"/api/tournaments/{night.tournament_id}"

    refused = admin_client.patch(url, json={"region": "EU"})

    assert refused.status_code == 400 and "Night Shift" in refused.json()["detail"]
    assert admin_client.patch(url, json={"region": "NA"}).status_code == 200


def test_move_match_between_tournaments(admin_client: TestClient, db: Session):
    match = _import(db)
    db.commit()
    first, second = (
        admin_client.post("/api/tournaments", json={"name": name}).json()["id"]
        for name in "AB"
    )
    url = f"/api/matches/{match.id}/tournament"
    for tournament_id in (first, second):
        moved = admin_client.put(url, json={"tournament_id": tournament_id})
        assert moved.json()["tournament_id"] == tournament_id

    assert admin_client.put(url, json={"tournament_id": 999}).status_code == 404
    current = admin_client.get(f"/api/matches/{match.id}").json()["tournament_id"]
    assert current == second
    assert (
        admin_client.put(url, json={"tournament_id": None}).json()["tournament_id"]
        is None
    )


def test_implausible_years_are_rejected(admin_client: TestClient, db: Session):
    night = _na_event(db, 67, date(2026, 12, 2))
    db.commit()
    start = "0026-12-02T19:00:00Z"
    body = {"name": "Cup", "region": "NA", "starts_at": start}
    event_body = {"region": "NA", "series_number": 5, "day": "0026-12-02"}

    for response in (
        admin_client.post("/api/tournaments", json=body),
        admin_client.patch(
            f"/api/tournaments/{night.tournament_id}", json={"starts_at": start}
        ),
        admin_client.patch(f"/api/review/events/{night.id}", json={"starts_at": start}),
        admin_client.post("/api/review/events", json=event_body),
    ):
        assert response.status_code == 422, response.text


def test_edits_only_change_what_they_name(admin_client: TestClient, db: Session):
    ids = [_team(db, "Cloud9").id, _team(db, "YFP").id]
    cup = admin_client.post("/api/tournaments", json={"name": "Cup"}).json()["id"]
    for team_id in (*ids, ids[0]):  # adding one twice is harmless
        done = admin_client.patch(
            f"/api/tournaments/{cup}", json={"add_team_ids": [team_id]}
        )
        assert done.status_code == 200
    assert admin_client.get("/api/tournaments").json()[0]["team_ids"] == ids

    link = "https://www.deadfrag.com/teams/x"
    admin_client.patch(f"/api/teams/{ids[0]}/details", json={"deadfrag_url": link})
    details = admin_client.get(f"/api/teams/{ids[0]}/details").json()
    assert details == {"region": "NA", "deadfrag_url": link}

    scheme = admin_client.post("/api/scoring-schemes", json={"name": "S"}).json()
    url = f"/api/scoring-schemes/{scheme['id']}"
    admin_client.patch(url, json={"points": {"kills": 8}})
    patched = admin_client.patch(url, json={"points": {"deaths": -2}})
    points = patched.json()["points"]
    assert points == {**scheme["points"], "kills": 8, "deaths": -2}


def test_steam_id64_is_not_an_account_id(admin_client: TestClient, db: Session):
    too_big = {"account_id": 76561198867323341}
    player_url = f"/api/players/{_player(db, 'Zeno').id}"
    assert admin_client.patch(player_url, json=too_big).status_code == 422
    assert (
        admin_client.post("/api/players", json={"name": "Z", **too_big}).status_code
        == 422
    )


# --- Importing matches again ---


def _with_new_stats(match_id: int = 147787526, **stats: int) -> dict[str, Any]:
    data = deepcopy(next(m for m in LOBBIES if m["match_id"] == match_id))
    for player in data["players"]:
        player["final_stats"].update(
            {"gun_damage": 0, "spirit_damage": 0, "melee_damage": 0} | stats
        )
    return data


def _forget_new_stats(db: Session, match: Match) -> None:
    """As a match that was imported before they were tracked."""
    for row in [*match.participants, *match.player_match_stats]:
        for name in ("denies", "barrier"):
            setattr(row, name, 0)
    db.commit()


def test_reimport_fills_in_new_stats_and_keeps_the_rest(
    admin_client: TestClient,
    db: Session,
    night: TournamentEvent,
    monkeypatch: pytest.MonkeyPatch,
):
    (match,) = candidates.approve(db, night, [147787526])
    db.execute(delete(MatchCandidate).where(MatchCandidate.valve_match_id != 147787526))
    standin = Player(name="Standin")
    db.add(standin)
    db.flush()
    accounts.assign_participant(db, match, C9_LOMEIN, standin)
    _forget_new_stats(db, match)
    teams = (match.team1_id, match.team2_id, match.tournament_id)
    # Moves since then must not change who played for whom.
    _player(db, "Zeno").team_id = _team(db, "YFP").id
    db.commit()
    data = _with_new_stats(denies=4, player_barriering=900, gun_damage=700)
    monkeypatch.setattr(deadlock_api, "fetch_matches", lambda _: {147787526: data})

    response = admin_client.post("/api/matches/reimport")

    assert response.json() == {"updated": 1, "failed": []}
    db.expire_all()
    assert (match.team1_id, match.team2_id, match.tournament_id) == teams
    row = next(p for p in match.participants if p.account_id == C9_LOMEIN)
    assert (row.player_id, row.manual) == (standin.id, True)
    stats = db.scalars(
        select(PlayerMatchStats).where(PlayerMatchStats.player_id == standin.id)
    ).one()
    assert (stats.denies, stats.barrier, stats.gun_damage) == (4, 900, 700)
    # Kept for when it is deleted and approved again.
    assert match.candidate is not None
    kept = deadlock_api.extract_player_stats(match.candidate.data)
    assert kept[C9_LOMEIN]["barrier"] == 900


def test_reimport_leaves_matches_it_cannot_fetch(
    admin_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
):
    missing, empty = _import(db), _import(db, 147812257)
    before = [p.player_damage for m in (missing, empty) for p in m.participants]
    without_stats = _with_new_stats(147812257)
    for player in without_stats["players"]:
        del player["final_stats"]
    monkeypatch.setattr(
        deadlock_api, "fetch_matches", lambda _: {147812257: without_stats}
    )

    def not_found(_: int) -> dict[str, Any]:
        raise deadlock_api.DeadlockApiError("not found")

    monkeypatch.setattr(deadlock_api, "fetch_match_metadata", not_found)

    response = admin_client.post("/api/matches/reimport")

    assert response.json() == {"updated": 0, "failed": [147787526, 147812257]}
    db.expire_all()
    after = [p.player_damage for m in (missing, empty) for p in m.participants]
    assert before == after and any(after)


def test_reimport_reports_when_the_api_is_down(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    def down(_: object) -> dict[int, Any]:
        raise deadlock_api.DeadlockApiError("down")

    monkeypatch.setattr(deadlock_api, "fetch_matches", down)
    assert admin_client.post("/api/matches/reimport").status_code == 502


def test_both_endpoints_give_the_same_damage_types(monkeypatch: pytest.MonkeyPatch):
    """Their damage matrices look different, and the bulk one has damage taken too."""
    path = Path(__file__).parent / "data" / "damage_matrix.json"
    page = [json.loads(path.read_text())]
    total = {
        p["account_id"]: p["final_stats"]["player_damage"] for p in page[0]["players"]
    }
    monkeypatch.setattr(deadlock_api, "_get", lambda *_: page)

    bulk = deadlock_api.fetch_matches([147787526])[147787526]

    assert all("damage_matrix" not in player for player in bulk["players"])
    single = deadlock_api.load_match_cache(147787526)
    assert single is not None
    expected = deadlock_api.extract_player_stats(single)
    names = ("gun_damage", "spirit_damage", "melee_damage")
    for account_id, stats in deadlock_api.extract_player_stats(bulk).items():
        parts = [stats[name] for name in names]
        assert parts == [expected[account_id][name] for name in names]
        assert 0 < sum(parts) <= total[account_id]


DAMAGE = ("gun_damage", "spirit_damage", "melee_damage")


def test_an_unreadable_damage_matrix_does_not_stop_the_search(
    monkeypatch: pytest.MonkeyPatch,
):
    path = Path(__file__).parent / "data" / "damage_matrix.json"
    good = json.loads(path.read_text())
    bad = deepcopy(good) | {"match_id": 1}
    bad["players"][0]["damage_matrix"] = [{"stat_type": "damage", "source": "Bullet"}]
    bad["players"][1]["damage_matrix"] = ["?"]
    monkeypatch.setattr(deadlock_api, "_get", lambda *_: [bad, good])

    found = deadlock_api.fetch_private_lobbies([1], NOW - timedelta(days=1), NOW)

    assert [deadlock_api.has_final_stats(match) for match in found] == [False, True]


def test_old_data_does_not_replace_damage_types_with_zeros(db: Session):
    match = _import(db)
    for row in match.participants:
        row.gun_damage = 700
    db.commit()
    old = next(m for m in LOBBIES if m["match_id"] == 147787526)
    assert not deadlock_api.has_final_stats(old)

    candidates.import_by_id(db, 147787526, old)

    assert {row.gun_damage for row in match.participants} == {700}


def test_reimport_also_completes_saved_lobbies(
    admin_client: TestClient,
    db: Session,
    night: TournamentEvent,
    monkeypatch: pytest.MonkeyPatch,
):
    """And asks the other endpoint when the first has no damage types."""
    db.execute(delete(MatchCandidate).where(MatchCandidate.valve_match_id != 147787526))
    db.commit()
    without = next(m for m in LOBBIES if m["match_id"] == 147787526)
    monkeypatch.setattr(deadlock_api, "fetch_matches", lambda _: {147787526: without})
    path = Path(__file__).parents[2] / "seed_data" / "matches" / "147787526.json"
    single = json.loads(path.read_text())
    monkeypatch.setattr(deadlock_api, "fetch_match_metadata", lambda _: single)

    response = admin_client.post("/api/matches/reimport")

    assert response.json() == {"updated": 0, "failed": []}
    db.expire_all()
    (match,) = candidates.approve(db, night, [147787526])
    assert all(
        sum(getattr(row, name) for name in DAMAGE) > 0 for row in match.participants
    )
