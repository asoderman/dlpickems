"""Who can be drafted, and the random offers made from them.

An offer is a list of entries: a player, or a "random qualifying player" of a region
whose last team is not known yet. Who that is gets decided when the team is added to
the tournament (see ``qualifiers``).
"""

import random
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Item, OfferEntry, Player
from dl_fantasy.services import weeks
from dl_fantasy.services.rosters import TeamHistory
from dl_fantasy.services.weeks import TEAMS_PER_EVENT, WeekPlan

# What offers are drawn with, unless they have to be repeatable.
_RANDOM = random.Random()

OFFER_SIZE = 3
PRICE_PER_GAME = 800
# Nobody is cheaper, so with fewer souls than this no pick or re-roll is possible.
MIN_PRICE = 800
# How many items (0..2) each offered player is randomly assigned.
MAX_ITEMS_PER_OFFER = 2
# An unknown team counts as this many players when picking at random.
PLAYERS_PER_TEAM = 6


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
    players = list(db.scalars(select(Player).order_by(Player.id)))
    prices: dict[int, int] = {}
    for event in plan.events:
        # The teams as they are on the day, also when looking back.
        when = event.starts_at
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


def _random_entries(
    pool: Pool, exclude: set[int], rng: random.Random, *, repeat: bool
) -> list[OfferEntry]:
    """Everyone who could be drafted, shuffled and without items.

    ``repeat`` allows several qualifying players of the same region.
    """
    entries = [
        OfferEntry(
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
            OfferEntry(
                player_id=None,
                qualifier_id=qualifier_id,
                known_team_ids=teams,
                price=MIN_PRICE,
                item_ids=[item.id for item in rng.sample(pool.items, 1)]
                if pool.items
                else [],
            )
            for _ in range(PLAYERS_PER_TEAM)
        ]
    rng.shuffle(entries)
    if repeat:
        return entries
    seen: set[int | None] = set()
    unique: list[OfferEntry] = []
    for entry in entries:
        if entry["qualifier_id"] is None:
            unique.append(entry)
        elif entry["qualifier_id"] not in seen:
            seen.add(entry["qualifier_id"])
            unique.append(entry)
    return unique


def make_offer(
    pool: Pool,
    exclude: set[int],
    reach: int | None = None,
    rng: random.Random = _RANDOM,
) -> list[OfferEntry]:
    """OFFER_SIZE random players with 0 to 2 items each, priced to match.

    A qualifying player always has one item, and the same price whatever it is.
    Nobody costs more than ``reach``, which can leave fewer players, or none.
    """
    entries = [
        entry
        for entry in _random_entries(pool, exclude, rng, repeat=False)
        if reach is None or entry["price"] <= reach
    ][:OFFER_SIZE]
    for entry in entries:
        if entry["player_id"] is None:
            continue
        entry["item_prices"] = []
        count = rng.randint(0, min(MAX_ITEMS_PER_OFFER, len(pool.items)))
        for item in rng.sample(pool.items, count):
            if reach is None or entry["price"] + item.price <= reach:
                entry["item_ids"].append(item.id)
                entry["item_prices"].append(item.price)
                entry["price"] += item.price
    return entries


def random_fill(
    pool: Pool, exclude: set[int], count: int, rng: random.Random = _RANDOM
) -> list[OfferEntry]:
    """Free players for the places a user can't afford to fill."""
    entries = _random_entries(pool, exclude, rng, repeat=True)[:count]
    for entry in entries:
        entry["price"] = 0
    return entries
