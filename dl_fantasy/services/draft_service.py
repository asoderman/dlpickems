"""Service for building and accepting draft offers.

Offers (which players/prices/items a user is currently being offered) live in an
in-memory store for now, so they can be validated server-side when accepted.
This is intended to be replaced by Redis later, so offer storage is kept
behind the small :class:`OfferStore` abstraction.

Offered players carry a random set of *items* (scoring modifiers). Those items
are persisted onto the drafted player's roster row when the offer is accepted,
so the drafted player keeps whatever items they were offered.
"""

import random
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import count

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import (
    Item,
    Match,
    MatchParticipant,
    Player,
    PlayerMatchStats,
    User,
    UserTeam,
    UserTeamPlayer,
)
from dl_fantasy.services import heroes

OFFER_SIZE = 3
# Max players a user can have on their team. Hardcoded for now.
MAX_TEAM_SIZE = 6
# Predetermined placeholder prices (multiples of 800, max 6400).
PRICES = [800, 1600, 3200, 6400]
# How many items (0..2) each offered player is randomly assigned.
MAX_ITEMS_PER_OFFER = 2
# How many of a player's latest matches are shown when drafting them.
RECENT_MATCHES = 3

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
    items: list[int] = field(default_factory=list)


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


def _random_items(item_pool: list[Item]) -> list[int]:
    """Pick 0..MAX_ITEMS_PER_OFFER random distinct item ids from the pool."""
    if not item_pool:
        return []
    count_ = random.randint(0, min(MAX_ITEMS_PER_OFFER, len(item_pool)))
    return [item.id for item in random.sample(item_pool, count_)]


def _drafted_player_ids(user_id: int) -> Select[tuple[int]]:
    """Ids of the players already on the user's draft team, as a subquery."""
    return (
        select(UserTeamPlayer.player_id)
        .join(UserTeam, UserTeamPlayer.user_team_id == UserTeam.id)
        .where(UserTeam.user_id == user_id, UserTeam.name == DEFAULT_TEAM_NAME)
    )


def create_offer(db: Session, user_id: int) -> Offer:
    """Build a fresh offer of OFFER_SIZE random players, each with random items.

    Players already on the user's draft team are never offered (accepting them
    would fail anyway), so the offer can be short when few players are left.
    """
    players = list(
        db.scalars(
            select(Player)
            .where(Player.id.not_in(_drafted_player_ids(user_id)))
            .order_by(func.random())
            .limit(OFFER_SIZE)
        )
    )
    item_pool = list(db.scalars(select(Item).order_by(Item.id)))
    offer = Offer(
        id=next(_offer_ids),
        user_id=user_id,
        status=OfferStatus.ACTIVE,
        players=[
            OfferPlayer(
                player_id=p.id,
                price=random.choice(PRICES),
                items=_random_items(item_pool),
            )
            for p in players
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

    The selected player is added to the default user team along with the items
    they were offered, the current offer is consumed, and a fresh offer is
    generated.
    """
    offer = offer_store.get_active(user_id)
    if offer is None or offer.id != offer_id:
        raise DraftOfferError("Offer not found or no longer active")
    offered_player = next(
        (op for op in offer.players if op.player_id == player_id), None
    )
    if offered_player is None:
        raise DraftOfferError("Player is not part of this offer")

    user = db.get(User, user_id)
    if user is None:
        raise DraftOfferError("User not found")
    player = db.get(Player, player_id)
    if player is None:
        raise DraftOfferError("Player not found")

    team = get_or_create_default_team(db, user)
    if len(team.roster) >= MAX_TEAM_SIZE:
        raise DraftOfferError("Team is already full")
    if any(rp.player_id == player.id for rp in team.roster):
        raise DraftOfferError("Player is already on this team")

    items = (
        list(db.scalars(select(Item).where(Item.id.in_(offered_player.items))))
        if offered_player.items
        else []
    )
    db.add(
        UserTeamPlayer(
            user_team=team, player=player, price=offered_player.price, items=items
        )
    )
    db.commit()

    offer.status = OfferStatus.ACCEPTED
    return create_offer(db, user_id)


def _items_by_id(db: Session, item_ids: list[int]) -> dict[int, Item]:
    return {
        item.id: item
        for item in db.scalars(select(Item).where(Item.id.in_(set(item_ids))))
    }


def recent_matches(
    db: Session, player_id: int, hero_names: dict[int, str]
) -> list[schemas.RecentMatch]:
    """The player's latest matches, newest first."""
    rows = db.execute(
        select(PlayerMatchStats, Match.date_played, MatchParticipant.hero_id)
        .join(Match, Match.id == PlayerMatchStats.match_id)
        # Stats don't record the hero; the participant they came from does.
        .outerjoin(
            MatchParticipant,
            (MatchParticipant.match_id == PlayerMatchStats.match_id)
            & (MatchParticipant.player_id == PlayerMatchStats.player_id),
        )
        .where(PlayerMatchStats.player_id == player_id)
        .order_by(Match.date_played.desc(), Match.id.desc())
        .limit(RECENT_MATCHES)
    )
    return [
        schemas.RecentMatch(
            match_id=stats.match_id,
            date_played=date_played,
            hero_id=hero_id,
            hero=hero_names.get(hero_id or 0),
            kills=stats.kills,
            deaths=stats.deaths,
            assists=stats.assists,
        )
        for stats, date_played, hero_id in rows
    ]


def players_in_offer(db: Session, offer: Offer) -> list[schemas.DraftPlayer]:
    """Resolve an offer's player/item IDs into DraftPlayer response objects."""
    player_ids = [op.player_id for op in offer.players]
    players_by_id = {
        p.id: p for p in db.scalars(select(Player).where(Player.id.in_(player_ids)))
    }
    all_item_ids = {item_id for op in offer.players for item_id in op.items}
    items_by_id = _items_by_id(db, list(all_item_ids))
    hero_names = heroes.load_names()

    players = []
    for op in offer.players:
        if op.player_id not in players_by_id:
            continue
        player = players_by_id[op.player_id]
        player_items = []
        for item_id in op.items:
            if item_id in items_by_id:
                player_items.append(items_by_id[item_id])
        players.append(
            schemas.DraftPlayer(
                id=op.player_id,
                name=player.name,
                team_id=player.team_id,
                price=op.price,
                items=player_items,
                recent_matches=recent_matches(db, op.player_id, hero_names),
            )
        )
    return players


def offer_to_schema(db: Session, offer: Offer) -> schemas.DraftOffer:
    return schemas.DraftOffer(
        id=offer.id,
        players=players_in_offer(db, offer),
        items=[],
    )


def user_team_to_schema(team: UserTeam) -> schemas.UserTeam:
    return schemas.UserTeam(
        id=team.id,
        name=team.name,
        user_id=team.user_id,
        players=[
            schemas.DraftedPlayer(
                id=row.player.id,
                name=row.player.name,
                team_id=row.player.team_id,
                price=row.price,
                items=row.items,
            )
            for row in team.roster
        ],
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
