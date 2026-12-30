"""The weekly draft: offers, souls, re-rolls, selling and qualifying players.

A user has one team per week, which starts with that week's budget. Everything
about a draft is stored on the :class:`UserTeam`, including the players currently
on offer, so reloading or restarting never gives a free re-roll.

An offer is a list of entries: a player, or a "random qualifying player" of a region
whose last team is not known yet. Who that is gets decided when the team is added to
the tournament (:func:`resolve_qualifiers`).
"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import NotRequired, TypedDict

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from dl_fantasy import schemas
from dl_fantasy.models import (
    Item,
    Player,
    Region,
    Tournament,
    User,
    UserTeam,
    UserTeamPlayer,
    Week,
)
from dl_fantasy.services import heroes, match_history, weeks
from dl_fantasy.services.rosters import TeamHistory, as_utc
from dl_fantasy.services.sync.candidates import team_ids_of
from dl_fantasy.services.weeks import TEAMS_PER_EVENT, WeekPlan, WeekStatus

OFFER_SIZE = 3
MAX_TEAM_SIZE = 6
REROLL_COST = 800
PRICE_PER_GAME = 800
# Nobody is cheaper, so with fewer souls than this no pick or re-roll is possible.
MIN_PRICE = 800
# How many items (0..2) each offered player is randomly assigned.
MAX_ITEMS_PER_OFFER = 2
# How many of a player's latest matches are shown when drafting them.
RECENT_MATCHES = 3
# An unknown team counts as this many players when picking at random.
PLAYERS_PER_TEAM = 6

DEFAULT_TEAM_NAME = "My Team"


class DraftError(Exception):
    """The requested change to the draft is not possible."""


class Entry(TypedDict):
    """One player on offer, as stored in ``UserTeam.offer``."""

    # Null for a random qualifying player.
    player_id: int | None
    qualifier_id: int | None
    known_team_ids: list[int]
    price: int
    item_ids: list[int]
    # What each item added to the price; they may cost something else by now.
    item_prices: NotRequired[list[int]]


@dataclass(frozen=True)
class Pool:
    """Who can be drafted for a week."""

    # Player id -> their price without items.
    prices: dict[int, int]
    # Tournaments whose qualifying team is unknown -> the teams that are known.
    qualifiers: dict[int, list[int]]
    items: list[Item]
    # Every tournament of the week.
    tournament_ids: list[int] = field(default_factory=list)


def build_pool(db: Session, plan: WeekPlan) -> Pool:
    games = weeks.games_before(db, plan)
    known = weeks.team_ids(db, plan)
    team_at = TeamHistory(db)
    players = list(db.scalars(select(Player)))
    prices: dict[int, int] = {}
    for event in plan.events:
        # The teams as they are on the day, also when looking back.
        when = as_utc(event.starts_at)
        for player in players:
            if team_at(player, when) in known[event.tournament_id]:
                prices[player.id] = max(
                    MIN_PRICE, PRICE_PER_GAME * games.get(player.id, 0)
                )
    return Pool(
        prices=prices,
        qualifiers={
            tournament_id: sorted(teams)
            for tournament_id, teams in known.items()
            if len(teams) == TEAMS_PER_EVENT - 1
        },
        items=list(db.scalars(select(Item).order_by(Item.id))),
        tournament_ids=plan.tournament_ids,
    )


def _random_entries(pool: Pool, exclude: set[int], *, repeat: bool) -> list[Entry]:
    """Everyone who could be drafted, shuffled and without items.

    ``repeat`` allows several qualifying players of the same region.
    """
    entries = [
        Entry(
            player_id=player_id,
            qualifier_id=None,
            known_team_ids=[],
            price=price,
            item_ids=[],
        )
        for player_id, price in pool.prices.items()
        if player_id not in exclude
    ]
    for qualifier_id, teams in pool.qualifiers.items():
        entries += [
            Entry(
                player_id=None,
                qualifier_id=qualifier_id,
                known_team_ids=teams,
                price=MIN_PRICE,
                item_ids=[item.id for item in random.sample(pool.items, 1)]
                if pool.items
                else [],
            )
            for _ in range(PLAYERS_PER_TEAM)
        ]
    random.shuffle(entries)
    if repeat:
        return entries
    seen: set[int | None] = set()
    unique: list[Entry] = []
    for entry in entries:
        if entry["qualifier_id"] is None:
            unique.append(entry)
        elif entry["qualifier_id"] not in seen:
            seen.add(entry["qualifier_id"])
            unique.append(entry)
    return unique


def make_offer(pool: Pool, exclude: set[int], reach: int | None = None) -> list[Entry]:
    """OFFER_SIZE random players with 0 to 2 items each, priced to match.

    A qualifying player always has one item, and the same price whatever it is.
    Nobody costs more than ``reach``, which can leave fewer players, or none.
    """
    entries = [
        entry
        for entry in _random_entries(pool, exclude, repeat=False)
        if reach is None or entry["price"] <= reach
    ][:OFFER_SIZE]
    for entry in entries:
        if entry["player_id"] is None:
            continue
        entry["item_prices"] = []
        count = random.randint(0, min(MAX_ITEMS_PER_OFFER, len(pool.items)))
        for item in random.sample(pool.items, count):
            if reach is None or entry["price"] + item.price <= reach:
                entry["item_ids"].append(item.id)
                entry["item_prices"].append(item.price)
                entry["price"] += item.price
    return entries


def random_fill(pool: Pool, exclude: set[int], count: int) -> list[Entry]:
    """Free players for the places a user can't afford to fill."""
    entries = _random_entries(pool, exclude, repeat=True)[:count]
    for entry in entries:
        entry["price"] = 0
    return entries


# --- A user's draft ---


def find_team(db: Session, user_id: int, week: Week | None) -> UserTeam | None:
    if week is None:
        return None
    return db.scalar(
        select(UserTeam).where(UserTeam.user_id == user_id, UserTeam.week_id == week.id)
    )


def _start_team(db: Session, user_id: int, plan: WeekPlan) -> UserTeam:
    week = weeks.get_or_create(db, plan)
    team = find_team(db, user_id, week)
    if team is None:
        team = UserTeam(
            name=DEFAULT_TEAM_NAME,
            user_id=user_id,
            week_id=week.id,
            souls=week.budget,
        )
        db.add(team)
        try:
            db.commit()
        except IntegrityError:
            # Another request of the same user created it first.
            db.rollback()
            team = find_team(db, user_id, week)
            if team is None:
                raise
    return team


def _drafted_ids(team: UserTeam) -> set[int]:
    return {row.player_id for row in team.roster if row.player_id is not None}


def _set_offer(team: UserTeam, offer: list[Entry]) -> None:
    team.offer = [dict(entry) for entry in offer]
    team.offer_number += 1


def _refund(row: UserTeamPlayer) -> int:
    return (row.price or 0) // 2


def _reach(team: UserTeam) -> int:
    """The souls a user would have after selling everyone.

    Selling doesn't change it, so an offer within reach stays that way.
    """
    return team.souls + sum(_refund(row) for row in team.roster)


def _next_offer(team: UserTeam, pool: Pool) -> None:
    """Offer new players the user could afford, unless the team is full."""
    full = len(team.roster) >= MAX_TEAM_SIZE
    offer = [] if full else make_offer(pool, _drafted_ids(team), _reach(team))
    if offer or team.offer:
        _set_offer(team, offer)


def _is_available(entry: dict, pool: Pool) -> bool:
    # A qualifying player stays available: once the team is known, whoever drafts
    # them gets one of its players at once.
    if entry["player_id"] is None:
        return entry["qualifier_id"] in pool.tournament_ids
    return entry["player_id"] in pool.prices


def _add(db: Session, team: UserTeam, entry: Entry) -> None:
    items = db.scalars(select(Item).where(Item.id.in_(entry["item_ids"]))).all()
    team.roster.append(
        UserTeamPlayer(
            player_id=entry["player_id"],
            qualifier_id=entry["qualifier_id"],
            known_team_ids=entry["known_team_ids"],
            price=entry["price"],
            items=list(items),
        )
    )


def _fill(db: Session, team: UserTeam, pool: Pool) -> None:
    missing = MAX_TEAM_SIZE - len(team.roster)
    for entry in random_fill(pool, _drafted_ids(team), missing):
        _add(db, team, entry)
    team.autofilled = True
    _set_offer(team, [])


def _can_fill(team: UserTeam) -> bool:
    """Whether the team has empty places that the user can't afford to fill."""
    return (
        not team.autofilled
        and len(team.roster) < MAX_TEAM_SIZE
        and (team.souls < MIN_PRICE or not team.offer)
    )


def _continue(db: Session, team: UserTeam, pool: Pool) -> None:
    """After paying: the next offer, or the end of the draft."""
    _next_offer(team, pool)
    if _can_fill(team):
        _fill(db, team, pool)


def get_draft(db: Session, user_id: int) -> schemas.Draft:
    """The user's draft for the current week, started if it is open."""
    at = weeks.now()
    plan = weeks.current(db, at)
    if plan is None:
        return schemas.Draft(team=None, souls=0, offer_id=0)
    if weeks.status(db, plan, at) is not WeekStatus.OPEN:
        return _to_schema(db, find_team(db, user_id, weeks.find(db, plan)))
    team = _start_team(db, user_id, plan)
    if not team.autofilled and len(team.roster) < MAX_TEAM_SIZE:
        pool = build_pool(db, plan)
        if not team.offer or not all(_is_available(e, pool) for e in team.offer):
            _next_offer(team, pool)
            try:
                db.commit()
            except StaleDataError:
                # Another tab was first; show what it got.
                db.rollback()
                db.refresh(team)
    return _to_schema(db, team)


def _change(
    db: Session, user_id: int, work: Callable[[UserTeam, Pool], None]
) -> schemas.Draft:
    """Change an open draft as one step, or raise without changing anything."""
    at = weeks.now()
    plan = weeks.current(db, at)
    if plan is None:
        raise DraftError("There is no upcoming week to draft for")
    status = weeks.status(db, plan, at)
    if status is WeekStatus.LOCKED:
        raise DraftError("This week's teams are locked")
    if status is WeekStatus.WAITING:
        raise DraftError("This week's draft is not open yet")
    team = _start_team(db, user_id, plan)
    if team.autofilled:
        raise DraftError("This team was filled at random and is final")
    try:
        work(team, build_pool(db, plan))
        db.flush()
        for tournament_id in plan.tournament_ids:
            resolve_qualifiers(db, tournament_id, team_id=team.id)
        db.commit()
    except StaleDataError:
        db.rollback()
        raise DraftError("Your draft just changed in another tab") from None
    except DraftError:
        db.rollback()
        raise
    return _to_schema(db, team)


def _check_offer(team: UserTeam, offer_id: int) -> None:
    if not team.offer or team.offer_number != offer_id:
        raise DraftError("Offer not found or no longer active")


def _pay(team: UserTeam, price: int) -> None:
    if price > team.souls:
        raise DraftError("Not enough souls")
    team.souls -= price


def accept(db: Session, user_id: int, offer_id: int, choice: int) -> schemas.Draft:
    """Draft the player at position ``choice`` of the offer."""

    def work(team: UserTeam, pool: Pool) -> None:
        if len(team.roster) >= MAX_TEAM_SIZE:
            raise DraftError("Team is already full")
        _check_offer(team, offer_id)
        if not 0 <= choice < len(team.offer):
            raise DraftError("Player is not part of this offer")
        entry = team.offer[choice]
        if not _is_available(entry, pool):
            raise DraftError("This player is no longer taking part this week")
        if entry["player_id"] in _drafted_ids(team):
            raise DraftError("This player is already on your team")
        _pay(team, entry["price"])
        _add(db, team, Entry(**entry))
        if entry["qualifier_id"] is not None:
            # Before the next offer, which mustn't include the same player.
            db.flush()
            resolve_qualifiers(db, entry["qualifier_id"], team_id=team.id)
        _continue(db, team, pool)

    return _change(db, user_id, work)


def reroll(db: Session, user_id: int, offer_id: int) -> schemas.Draft:
    def work(team: UserTeam, pool: Pool) -> None:
        _check_offer(team, offer_id)
        _pay(team, REROLL_COST)
        _continue(db, team, pool)

    return _change(db, user_id, work)


def sell(db: Session, user_id: int, slot_id: int) -> schemas.Draft:
    """Sell a player back for half their price. The offer stays the same."""

    def work(team: UserTeam, pool: Pool) -> None:
        if len(team.roster) >= MAX_TEAM_SIZE:
            raise DraftError("Your team is complete, so you can't sell anyone")
        row = next((row for row in team.roster if row.id == slot_id), None)
        if row is None:
            raise DraftError("Player is not on your team")
        # Only possible after an admin reopened a team that was filled at random.
        if row.price == 0:
            raise DraftError("This player was free, so they can't be sold")
        team.souls += _refund(row)
        team.roster.remove(row)
        db.flush()
        if not team.offer:
            _next_offer(team, pool)

    return _change(db, user_id, work)


def fill(db: Session, user_id: int) -> schemas.Draft:
    """Fill the empty places at random, for a user who can't afford anything.

    Selling can leave them there. That doesn't fill the team by itself, since they
    may want to sell more.
    """

    def work(team: UserTeam, pool: Pool) -> None:
        if not _can_fill(team):
            raise DraftError("You can still afford players")
        _fill(db, team, pool)

    return _change(db, user_id, work)


# --- Corrections by admins, possible at any time ---


def _recheck_offer(team: UserTeam) -> None:
    """Drop the offer if it is out of reach now; the user's next visit makes one."""
    reach = _reach(team)
    if any(entry["price"] > reach for entry in team.offer):
        team.offer = []


def take_back(db: Session, team: UserTeam, slot_id: int, *, reimburse: bool) -> None:
    """Remove a player. The user can fill the place again while the draft is open."""
    row = next((row for row in team.roster if row.id == slot_id), None)
    if row is None:
        raise DraftError("Player is not on this team")
    if reimburse:
        team.souls += row.price or 0
    team.roster.remove(row)
    # A team that was filled at random is final, but now it has an empty place.
    team.autofilled = False
    _recheck_offer(team)
    if not team.roster:
        # Scoring the week again leaves out empty teams, so it wouldn't fix this.
        team.score = None
    db.flush()


def give_souls(team: UserTeam, amount: int) -> None:
    if team.souls + amount < 0:
        raise DraftError(f"They only have {team.souls} souls")
    team.souls += amount
    _recheck_offer(team)


# --- Qualifying players ---


def resolve_qualifiers(
    db: Session, tournament_id: int, *, team_id: int | None = None
) -> None:
    """Give "random qualifying players" a real one, once their team is known.

    ``team_id`` limits this to one user team.
    """
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    query = select(UserTeamPlayer).where(
        UserTeamPlayer.qualifier_id == tournament_id,
        UserTeamPlayer.player_id.is_(None),
    )
    if team_id is not None:
        query = query.where(UserTeamPlayer.user_team_id == team_id)
    rows = db.scalars(query.order_by(UserTeamPlayer.id)).all()
    if not rows:
        return
    teams = team_ids_of(db, tournament_id)
    if len(teams) < TEAMS_PER_EVENT:
        return
    team_at = TeamHistory(db)
    when = as_utc(event.starts_at)
    team_of = {p.id: team_at(p, when) for p in db.scalars(select(Player))}
    for row in rows:
        qualified = teams - set(row.known_team_ids)
        taken = _drafted_ids(row.user_team)
        choices = [
            player_id
            for player_id, team in team_of.items()
            if team in qualified and player_id not in taken
        ]
        if choices:
            row.player_id = random.choice(choices)
            if any(e["player_id"] == row.player_id for e in row.user_team.offer):
                row.user_team.offer = []
            db.flush()


def forget_qualifiers(db: Session, tournament_id: int) -> None:
    """After a team was removed: its qualifying players are unknown again.

    They may have changed teams since, so this looks for anyone who isn't on a team
    that could be the qualifier.
    """
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    rows = db.scalars(
        select(UserTeamPlayer).where(
            UserTeamPlayer.qualifier_id == tournament_id,
            UserTeamPlayer.player_id.is_not(None),
        )
    ).all()
    teams = team_ids_of(db, tournament_id)
    team_at = TeamHistory(db)
    when = as_utc(event.starts_at)
    for row in rows:
        if row.player is not None and team_at(row.player, when) not in (
            teams - set(row.known_team_ids)
        ):
            row.player_id = None
    db.flush()


def update_known_teams(db: Session, tournament_id: int) -> None:
    """After the teams changed, and the qualifier is still to come.

    Whoever is added next is the qualifier, so a team that replaced a wrong one must
    count as known.
    """
    teams = sorted(team_ids_of(db, tournament_id))
    if len(teams) >= TEAMS_PER_EVENT:
        return
    for row in db.scalars(
        select(UserTeamPlayer).where(
            UserTeamPlayer.qualifier_id == tournament_id,
            UserTeamPlayer.player_id.is_(None),
        )
    ):
        row.known_team_ids = teams
    for team in db.scalars(select(UserTeam)):
        if any(entry["qualifier_id"] == tournament_id for entry in team.offer):
            team.offer = [
                {**entry, "known_team_ids": teams}
                if entry["qualifier_id"] == tournament_id
                else entry
                for entry in team.offer
            ]
    db.flush()


def drop_absent_players(db: Session, player_ids: set[int]) -> None:
    """After players or their teams changed: drop those who no longer play.

    Users are paid back, or get another qualifying player in place of one. Only until
    the week locks: after that they couldn't draft anyone else.
    """
    at = weeks.now()
    for plan in weeks.plans(db):
        week = weeks.find(db, plan) if plan.locks_at > at else None
        if week is None:
            continue
        absent = player_ids - build_pool(db, plan).prices.keys()
        rows = db.scalars(
            select(UserTeamPlayer)
            .join(UserTeam)
            .where(UserTeam.week_id == week.id, UserTeamPlayer.player_id.in_(absent))
        ).all()
        for row in rows:
            if row.qualifier_id is None:
                take_back(db, row.user_team, row.id, reimburse=True)
            else:
                row.player_id = None
        db.flush()
        for tournament_id in plan.tournament_ids:
            resolve_qualifiers(db, tournament_id)


def refund_removed_teams(db: Session, tournament_id: int, removed: set[int]) -> None:
    """After teams were removed: pay users back for the players of them they picked."""
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    when = as_utc(event.starts_at)
    team_at = TeamHistory(db)
    players = db.scalars(select(Player)).all()
    drop_absent_players(db, {p.id for p in players if team_at(p, when) in removed})


def forget_tournament(db: Session, tournament_id: int) -> None:
    """Before a tournament is deleted: nobody will qualify from it any more.

    Qualifying players who are still unknown are taken off and paid back. Known ones
    stay, like anyone else who was drafted.
    """
    for row in db.scalars(
        select(UserTeamPlayer).where(UserTeamPlayer.qualifier_id == tournament_id)
    ).all():
        if row.player_id is None:
            take_back(db, row.user_team, row.id, reimburse=True)
        else:
            row.qualifier = None
    for team in db.scalars(select(UserTeam)):
        if any(entry["qualifier_id"] == tournament_id for entry in team.offer):
            team.offer = []
    db.flush()


# --- References no foreign key covers (see ``services/deletion``) ---


def forget_player(db: Session, player_id: int) -> None:
    """Before a player is deleted: take them off every team and offer.

    Users get back what they paid while they can still draft someone else.
    """
    at = weeks.now()
    unlocked = {plan.starts_on for plan in weeks.plans(db) if plan.locks_at > at}
    for row in db.scalars(
        select(UserTeamPlayer).where(UserTeamPlayer.player_id == player_id)
    ).all():
        week = row.user_team.week
        reimburse = week is not None and week.starts_on in unlocked
        take_back(db, row.user_team, row.id, reimburse=reimburse)
    for team in db.scalars(select(UserTeam)):
        if any(entry["player_id"] == player_id for entry in team.offer):
            team.offer = []


def _without_item(entry: dict, item: Item) -> dict:
    if item.id not in entry["item_ids"]:
        return entry
    index = entry["item_ids"].index(item.id)
    prices = list(entry.get("item_prices", []))
    # Offers from before item prices were stored used the current one.
    paid = prices.pop(index) if index < len(prices) else item.price
    changed = {
        **entry,
        "item_ids": [i for i in entry["item_ids"] if i != item.id],
        "item_prices": prices,
    }
    # A qualifying player's item was free.
    if entry["player_id"] is not None:
        changed["price"] = max(MIN_PRICE, entry["price"] - paid)
    return changed


def forget_item(db: Session, item: Item) -> None:
    """Before an item is deleted: offers lose it, and what it cost."""
    for team in db.scalars(select(UserTeam)):
        if any(item.id in entry["item_ids"] for entry in team.offer):
            team.offer = [_without_item(entry, item) for entry in team.offer]


# --- Responses ---


def recent_matches(
    db: Session, player_id: int, hero_names: dict[int, str]
) -> list[schemas.RecentMatch]:
    """The player's latest matches, newest first."""
    rows = db.execute(
        match_history.stats_with_participants(player_id).limit(RECENT_MATCHES)
    )
    return [
        schemas.RecentMatch(
            match_id=match.id,
            date_played=match.date_played,
            hero_id=None if participant is None else participant.hero_id,
            hero=(
                None
                if participant is None
                else hero_names.get(participant.hero_id or 0)
            ),
            kills=stats.kills,
            deaths=stats.deaths,
            assists=stats.assists,
        )
        for stats, match, participant in rows
    ]


def qualifier_name(region: Region | None) -> str:
    return " ".join(
        ["Random", *([region.value] if region else []), "qualifying player"]
    )


def _price_parts(entry: Entry, items: Sequence[Item]) -> list[schemas.PricePart]:
    if entry["price"] == 0:
        return []
    # Offers from before item prices were stored use the current ones.
    paid = dict(zip(entry["item_ids"], entry.get("item_prices", []), strict=False))
    # A qualifying player's item is free.
    free = entry["player_id"] is None
    parts = [
        schemas.PricePart(
            label=item.name,
            item_id=item.id,
            price=0 if free else paid.get(item.id, item.price),
        )
        for item in items
    ]
    base = entry["price"] - sum(part.price for part in parts)
    if base < MIN_PRICE:
        return []
    label = (
        f"{base // PRICE_PER_GAME} games last week" if base > MIN_PRICE else "Player"
    )
    return [schemas.PricePart(label=label, price=base), *parts]


def offer_to_schema(db: Session, offer: list[Entry]) -> list[schemas.DraftPlayer]:
    hero_names = heroes.load_names()
    result: list[schemas.DraftPlayer] = []
    for choice, entry in enumerate(offer):
        player = (
            None if entry["player_id"] is None else db.get(Player, entry["player_id"])
        )
        tournament = (
            None
            if entry["qualifier_id"] is None
            else db.get(Tournament, entry["qualifier_id"])
        )
        region = None if tournament is None else tournament.region
        items = db.scalars(select(Item).where(Item.id.in_(entry["item_ids"]))).all()
        result.append(
            schemas.DraftPlayer(
                choice=choice,
                id=None if player is None else player.id,
                name=qualifier_name(region) if player is None else player.name,
                team_id=None if player is None else player.team_id,
                qualifier_region=region,
                price=entry["price"],
                price_parts=_price_parts(entry, items),
                items=[schemas.Item.model_validate(item) for item in items],
                recent_matches=(
                    [] if player is None else recent_matches(db, player.id, hero_names)
                ),
            )
        )
    return result


def _to_schema(db: Session, team: UserTeam | None) -> schemas.Draft:
    if team is None:
        return schemas.Draft(team=None, souls=0, offer_id=0)
    return schemas.Draft(
        team=user_team_to_schema(team),
        souls=team.souls,
        autofilled=team.autofilled,
        offer_id=team.offer_number,
        offer=offer_to_schema(db, [Entry(**entry) for entry in team.offer]),
        can_fill=_can_fill(team),
    )


def _drafted_player(row: UserTeamPlayer) -> schemas.DraftedPlayer:
    region = None if row.qualifier is None else row.qualifier.region
    return schemas.DraftedPlayer(
        slot_id=row.id,
        id=row.player_id,
        name=qualifier_name(region) if row.player is None else row.player.name,
        team_id=None if row.player is None else row.player.team_id,
        qualifier_region=region,
        price=row.price,
        items=row.items,
    )


def user_team_to_schema(team: UserTeam) -> schemas.UserTeam:
    return schemas.UserTeam(
        id=team.id,
        name=team.name,
        user_id=team.user_id,
        players=[_drafted_player(row) for row in team.roster],
    )


def visible_teams(
    db: Session, teams: list[UserTeam], viewer: User | None
) -> list[schemas.UserTeam]:
    """Teams as others may see them: without the players until their week locks."""
    at = weeks.now()
    by_monday = {plan.starts_on: plan for plan in weeks.plans(db)}
    result: list[schemas.UserTeam] = []
    for team in teams:
        shown = user_team_to_schema(team)
        shown.owner_name = team.user.display_name
        if team.week is not None:
            plan = by_monday.get(team.week.starts_on)
            shown.week_name = None if plan is None else plan.name
            own = viewer is not None and viewer.id == team.user_id
            if not own and (plan is None or plan.locks_at > at):
                shown.hidden = True
                shown.players = []
            elif team.score is not None:
                shown.score = team.score.total
                shown.breakdown = team.score.breakdown.get("players", [])
        result.append(shown)
    return result
