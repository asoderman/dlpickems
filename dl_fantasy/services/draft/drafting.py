"""What users do in the weekly draft: pick, re-roll, sell and fill.

A user has one team per week, which starts with that week's budget. Everything
about a draft is stored on the :class:`UserTeam`, including the players currently
on offer, so reloading or restarting never gives a free re-roll.
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from dl_fantasy import schemas
from dl_fantasy.models import Item, OfferEntry, UserTeam, UserTeamPlayer, Week
from dl_fantasy.services import weeks
from dl_fantasy.services.draft import qualifiers
from dl_fantasy.services.draft.offers import Pool, build_pool, make_offer, random_fill
from dl_fantasy.services.draft.responses import draft_to_schema
from dl_fantasy.services.draft.user_teams import (
    MAX_TEAM_SIZE,
    DraftError,
    can_fill,
    drafted_ids,
    reach_of,
    refund,
)
from dl_fantasy.services.weeks import WeekPlan, WeekStatus

REROLL_COST = 800
DEFAULT_TEAM_NAME = "My Team"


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


def _set_offer(team: UserTeam, offer: list[OfferEntry]) -> None:
    team.offer = offer
    team.offer_number += 1


def _next_offer(team: UserTeam, pool: Pool) -> None:
    """Offer new players the user could afford, unless the team is full."""
    full = len(team.roster) >= MAX_TEAM_SIZE
    offer = [] if full else make_offer(pool, drafted_ids(team), reach_of(team))
    if offer or team.offer:
        _set_offer(team, offer)


def _is_available(entry: OfferEntry, pool: Pool, team: UserTeam) -> bool:
    # A qualifying player stays available: once the team is known, whoever drafts
    # them gets one of its players at once.
    if entry["player_id"] is None:
        return entry["qualifier_id"] in pool.tournament_ids
    drafted = drafted_ids(team)
    replacing = pool.without_replaced(drafted) - drafted
    return entry["player_id"] in pool.prices.keys() - replacing


def _add(db: Session, team: UserTeam, entry: OfferEntry) -> None:
    items = db.scalars(
        select(Item).where(Item.id.in_(entry["item_ids"])).order_by(Item.id)
    ).all()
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
    for entry in random_fill(pool, drafted_ids(team), missing):
        _add(db, team, entry)
    team.autofilled = True
    _set_offer(team, [])


def _continue(db: Session, team: UserTeam, pool: Pool) -> None:
    """After paying: the next offer, or the end of the draft."""
    _next_offer(team, pool)
    if can_fill(team):
        _fill(db, team, pool)


def get_draft(db: Session, user_id: int) -> schemas.Draft:
    """The user's draft for the current week, started if it is open."""
    at = weeks.now()
    plan = weeks.current(db, at)
    if plan is None:
        return schemas.Draft(team=None, souls=0, offer_id=0)
    if weeks.status(db, plan, at) is not WeekStatus.OPEN:
        return draft_to_schema(db, find_team(db, user_id, weeks.find(db, plan)))
    team = _start_team(db, user_id, plan)
    if not team.autofilled and len(team.roster) < MAX_TEAM_SIZE:
        pool = build_pool(db, plan)
        if not team.offer or not all(_is_available(e, pool, team) for e in team.offer):
            _next_offer(team, pool)
            try:
                db.commit()
            except StaleDataError:
                # Another tab was first; show what it got.
                db.rollback()
                db.refresh(team)
    return draft_to_schema(db, team)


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
            qualifiers.resolve(db, tournament_id, team_id=team.id)
        db.commit()
    except StaleDataError:
        db.rollback()
        raise DraftError("Your draft just changed in another tab") from None
    except DraftError:
        db.rollback()
        raise
    return draft_to_schema(db, team)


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
        if not _is_available(entry, pool, team):
            raise DraftError("This player is no longer taking part this week")
        if entry["player_id"] in drafted_ids(team):
            raise DraftError("This player is already on your team")
        _pay(team, entry["price"])
        _add(db, team, entry)
        if entry["qualifier_id"] is not None:
            # Before the next offer, which mustn't include the same player.
            db.flush()
            qualifiers.resolve(db, entry["qualifier_id"], team_id=team.id)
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
        team.souls += refund(row)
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
        if not can_fill(team):
            raise DraftError("You can still afford players")
        _fill(db, team, pool)

    return _change(db, user_id, work)
