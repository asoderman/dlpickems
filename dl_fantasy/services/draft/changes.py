"""When players, teams or items change or disappear while people are drafting them.

This includes references no foreign key covers (see ``services/deletion``).
"""

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Item,
    OfferEntry,
    Player,
    StandIn,
    TournamentEvent,
    UserTeam,
    UserTeamPlayer,
)
from dl_fantasy.services import stand_ins, weeks
from dl_fantasy.services.draft import qualifiers
from dl_fantasy.services.draft.offers import MIN_PRICE, build_pool
from dl_fantasy.services.draft.user_teams import take_back
from dl_fantasy.services.rosters import Lineup


def drop_absent_players(db: Session, player_ids: set[int]) -> None:
    """After players or their teams changed: drop those who no longer play.

    Users are paid back, or get another qualifying player in place of one. Only until
    the week locks: after that they couldn't draft anyone else. Players who are out
    while their team plays stay, for the points of their stand-in.
    """
    at = weeks.now()
    lineup = Lineup(db)
    players = db.scalars(select(Player).where(Player.id.in_(player_ids))).all()
    for plan in weeks.plans(db):
        week = weeks.find(db, plan) if plan.locks_at > at else None
        if week is None:
            continue
        known = weeks.team_ids(db, plan)
        on_roster = {
            player.id
            for event in plan.events
            for player in players
            if lineup.roster(player, event.starts_at) in known[event.tournament_id]
        }
        absent = player_ids - build_pool(db, plan).prices.keys() - on_roster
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
            qualifiers.resolve(db, tournament_id)


def events_moved(
    db: Session, moved: Iterable[tuple[TournamentEvent, datetime, datetime]]
) -> None:
    """After events got other times: keep their stand-ins, and pay back any who aren't.

    ``moved`` has each event with its old start and end.
    """
    stand_ins.follow_events(db, moved)
    involved = {
        id_
        for pair in db.execute(select(StandIn.absent_id, StandIn.player_id))
        for id_ in pair
        if id_ is not None
    }
    if involved:
        drop_absent_players(db, involved)


def refund_removed_teams(db: Session, tournament_id: int, removed: set[int]) -> None:
    """After teams were removed: pay users back for the players of them they picked."""
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    when = event.starts_at
    lineup = Lineup(db)
    drop_absent_players(
        db,
        {
            player.id
            for player in db.scalars(select(Player))
            if {lineup(player, when, removed), lineup.roster(player, when)} & removed
        },
    )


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


def _without_item(entry: OfferEntry, item: Item) -> OfferEntry:
    if item.id not in entry["item_ids"]:
        return entry
    index = entry["item_ids"].index(item.id)
    prices = list(entry.get("item_prices", []))
    # Offers from before item prices were stored used the current one.
    paid = prices.pop(index) if index < len(prices) else item.price
    changed: OfferEntry = {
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
