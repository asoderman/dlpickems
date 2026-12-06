"""Service for building and accepting draft offers.

Offers (which players/prices a user is currently being offered) live in an
in-memory store for now, so they can be validated server-side when accepted.
This is intended to be replaced by Redis later, so offer storage is kept
behind the small :class:`OfferStore` abstraction.
"""

import random
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import count

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Player, User, UserTeam

OFFER_SIZE = 6
# Max players a user can have on their team. Hardcoded for now.
MAX_TEAM_SIZE = 6
# Predetermined placeholder prices (multiples of 800, max 6400).
PRICES = [800, 1600, 3200, 6400]

DEFAULT_USERNAME = "draft_user"  # TEMP until auth
DEFAULT_TEAM_NAME = "My Team"

_offer_ids = count(1)


class OfferStatus(StrEnum):
    ACTIVE = "active"
    ACCEPTED = "accepted"


@dataclass(frozen=True)
class OfferPlayer:
    player_id: int
    price: int
    modifiers: list[int] = field(default_factory=list)


@dataclass
class Offer:
    id: int
    user_id: int
    status: OfferStatus
    players: list[OfferPlayer] = field(default_factory=list)


class DraftOfferError(Exception):
    """Raised when an offer cannot be accepted (missing/invalid/stale)."""


class OfferStore:
    """In-memory active-offer-per-user store.

    TODO: replace with Redis (keyed by user id) once available.
    """

    def __init__(self) -> None:
        self._offers: dict[int, Offer] = {}

    def get_active(self, user_id: int) -> Offer | None:
        offer = self._offers.get(user_id)
        if offer is not None and offer.status == OfferStatus.ACTIVE:
            return offer
        return None

    def set_active(self, offer: Offer) -> None:
        self._offers[offer.user_id] = offer

    def clear(self) -> None:
        self._offers.clear()


offer_store = OfferStore()


def get_or_create_default_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.username == DEFAULT_USERNAME))
    if user is None:
        user = User(username=DEFAULT_USERNAME)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def get_or_create_default_team(db: Session, user: User) -> UserTeam:
    team = db.scalar(
        select(UserTeam).where(
            UserTeam.user_id == user.id, UserTeam.name == DEFAULT_TEAM_NAME
        )
    )
    if team is None:
        team = UserTeam(name=DEFAULT_TEAM_NAME, user_id=user.id)
        db.add(team)
        db.commit()
        db.refresh(team)
    return team


def create_offer(db: Session, user_id: int) -> Offer:
    """Build a fresh offer of OFFER_SIZE random players with placeholder prices."""
    players = list(db.scalars(select(Player).order_by(func.random()).limit(OFFER_SIZE)))
    offer = Offer(
        id=next(_offer_ids),
        user_id=user_id,
        status=OfferStatus.ACTIVE,
        players=[
            OfferPlayer(player_id=p.id, price=random.choice(PRICES)) for p in players
        ],
    )
    offer_store.set_active(offer)
    return offer


def get_active_offer(db: Session, user_id: int) -> Offer:
    """Return the user's current active offer, creating one if none exists."""
    offer = offer_store.get_active(user_id)
    if offer is None:
        offer = create_offer(db, user_id)
    return offer


def accept_offer(db: Session, user_id: int, offer_id: int, player_id: int) -> Offer:
    """Validate and accept an offer, returning the user's next offer.

    The selected player is added to the default user team, the current offer
    is consumed, and a fresh offer is generated.
    """
    offer = offer_store.get_active(user_id)
    if offer is None or offer.id != offer_id:
        raise DraftOfferError("Offer not found or no longer active")
    if not any(op.player_id == player_id for op in offer.players):
        raise DraftOfferError("Player is not part of this offer")

    user = db.get(User, user_id)
    if user is None:
        raise DraftOfferError("User not found")
    player = db.get(Player, player_id)
    if player is None:
        raise DraftOfferError("Player not found")

    team = get_or_create_default_team(db, user)
    if len(team.players) >= MAX_TEAM_SIZE:
        raise DraftOfferError("Team is already full")
    if player not in team.players:
        team.players.append(player)
        db.commit()

    offer.status = OfferStatus.ACCEPTED
    return create_offer(db, user_id)


def players_in_offer(db: Session, offer: Offer) -> list[schemas.DraftPlayer]:
    player_ids = [op.player_id for op in offer.players]
    by_id = {
        player.id: player
        for player in db.scalars(select(Player).where(Player.id.in_(player_ids)))
    }
    return [
        schemas.DraftPlayer(
            id=op.player_id,
            name=by_id[op.player_id].name,
            team_id=by_id[op.player_id].team_id,
            price=op.price,
            modifiers=op.modifiers,
        )
        for op in offer.players
        if op.player_id in by_id
    ]


def offer_to_schema(db: Session, offer: Offer) -> schemas.DraftOffer:
    return schemas.DraftOffer(
        id=offer.id,
        players=players_in_offer(db, offer),
        modifiers=[],
    )


# Randomised selection used to be the sole concern here; kept for testability.
def build_draft_offer(db: Session) -> list[Player]:
    """Return OFFER_SIZE random players to present for drafting."""
    return list(db.scalars(select(Player).order_by(func.random()).limit(OFFER_SIZE)))


def random_price() -> int:
    """Placeholder price: a random pick from the predetermined PRICES list.

    TODO: might need fair pricing logic.
    """
    return random.choice(PRICES)
