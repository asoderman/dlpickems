"""The souls and places of a user's team, and how admins correct them."""

from sqlalchemy.orm import Session

from dl_fantasy.models import UserTeam, UserTeamPlayer
from dl_fantasy.services.draft.offers import MIN_PRICE

MAX_TEAM_SIZE = 6


class DraftError(Exception):
    """The requested change to the draft is not possible."""


def drafted_ids(team: UserTeam) -> set[int]:
    return {row.player_id for row in team.roster if row.player_id is not None}


def refund(row: UserTeamPlayer) -> int:
    return (row.price or 0) // 2


def reach_of(team: UserTeam) -> int:
    """The souls a user would have after selling everyone.

    Selling doesn't change it, so an offer within reach stays that way.
    """
    return team.souls + sum(refund(row) for row in team.roster)


def can_fill(team: UserTeam) -> bool:
    """Whether the team has empty places that the user can't afford to fill."""
    return (
        not team.autofilled
        and len(team.roster) < MAX_TEAM_SIZE
        and (team.souls < MIN_PRICE or not team.offer)
    )


def _recheck_offer(team: UserTeam) -> None:
    """Drop the offer if it is out of reach now; the user's next visit makes one."""
    reach = reach_of(team)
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
