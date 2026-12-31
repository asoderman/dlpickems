"""Who can be drafted, and the random offers made from them.

An offer is a list of entries: a player, or a "random qualifying player" of a region
whose last team is not known yet. Who that is gets decided when the team is added to
the tournament (see ``qualifiers``).
"""

import random
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Item, ItemSet, OfferEntry, Player
from dl_fantasy.services import weeks
from dl_fantasy.services.rosters import Lineup
from dl_fantasy.services.weeks import TEAMS_PER_EVENT, WeekPlan

# What offers are drawn with, unless they have to be repeatable.
_RANDOM = random.Random()

OFFER_SIZE = 3
PRICE_PER_GAME = 800
# Nobody is cheaper, so with fewer souls than this no pick or re-roll is possible.
MIN_PRICE = 800
# How many items (0..2) each offered player is randomly assigned.
MAX_ITEMS_PER_OFFER = 2
# Games a player is charged for -> how likely each item price is, in percent. Items
# bring more to those who play more, so they mostly get the cheaper ones.
ITEM_ODDS = {
    1: {800: 10, 1600: 15, 3200: 35, 6400: 40},
    2: {800: 20, 1600: 30, 3200: 30, 6400: 20},
    3: {800: 35, 1600: 35, 3200: 20, 6400: 10},
    4: {800: 45, 1600: 35, 3200: 15, 6400: 5},
}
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
    # Stand-ins -> whom they replace.
    replaced: dict[int, set[int]] = field(default_factory=dict)

    def without_replaced(self, drafted: set[int]) -> set[int]:
        """The players someone with this team can't get.

        Besides those they have, whoever stands in for one: they get the points of
        those already.
        """
        return drafted | {
            stand_in for stand_in, absent in self.replaced.items() if absent & drafted
        }


def build_pool(db: Session, plan: WeekPlan) -> Pool:
    games = weeks.games_before(db, plan)
    known = weeks.team_ids(db, plan)
    lineup = Lineup(db)
    players = list(db.scalars(select(Player).order_by(Player.id)))
    prices: dict[int, int] = {}
    replaced: dict[int, set[int]] = {}
    for event in plan.events:
        # The teams as they are on the day, also when looking back.
        when, playing = event.starts_at, known[event.tournament_id]
        for player in players:
            if lineup(player, when, playing) in playing:
                prices[player.id] = max(
                    MIN_PRICE, PRICE_PER_GAME * games.get(player.id, 0)
                )
        for stand_in, absent in lineup.replaced(when, playing).items():
            replaced[stand_in] = replaced.get(stand_in, set()) | absent
    return Pool(
        prices=prices,
        qualifiers={
            tournament_id: sorted(teams)
            for tournament_id, teams in known.items()
            if len(teams) == TEAMS_PER_EVENT - 1
        },
        items=list(
            db.scalars(
                select(Item)
                .join(ItemSet, ItemSet.id == Item.item_set_id)
                .where(ItemSet.is_active)
                .order_by(Item.id)
            )
        ),
        tournament_ids=plan.tournament_ids,
        replaced=replaced,
    )


def build_past_pool(db: Session, plan: WeekPlan) -> Pool:
    """The pool of a week that is over: only those who played, known or not before.

    Anyone else would score nothing. That includes stand-ins no admin recorded, but not
    players who were out for only some matches: their stand-in is there for them.
    """
    pool = build_pool(db, plan)
    before = weeks.games_before(db, plan)
    played = weeks.games_played(db, plan)
    lineup = Lineup(db)
    known = weeks.team_ids(db, plan)
    absent = {
        id_
        for event in plan.events
        for id_ in lineup.absent_ids(event.starts_at, known[event.tournament_id])
    }
    prices = {id_: price for id_, price in pool.prices.items() if id_ in played}
    for player_id in sorted(played.keys() - prices.keys() - absent):
        prices[player_id] = max(MIN_PRICE, PRICE_PER_GAME * before.get(player_id, 0))
    # Nobody is still to qualify.
    return Pool(prices=prices, qualifiers={}, items=pool.items, replaced=pool.replaced)


def _random_entries(
    pool: Pool, exclude: set[int], rng: random.Random, *, repeat: bool
) -> list[OfferEntry]:
    """Everyone who could be drafted, shuffled and without items.

    ``repeat`` allows several qualifying players of the same region.
    """
    exclude = pool.without_replaced(exclude)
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


def _random_items(
    items: list[Item],
    count: int,
    base_price: int,
    reach: int | None,
    rng: random.Random,
) -> list[Item]:
    """Different items, by the ``ITEM_ODDS`` of a player with this price.

    First their price is drawn and then one of the items that cost that, so how many
    of them a set has doesn't matter. Prices without items left are not drawn, nor
    those that would take the player and their items over ``reach``.
    """
    odds = ITEM_ODDS[min(max(base_price // PRICE_PER_GAME, 1), max(ITEM_ODDS))]
    left = list(items)
    total = base_price
    picked: list[Item] = []
    for _ in range(count):
        if reach is not None:
            left = [item for item in left if total + item.price <= reach]
        if not left:
            break
        prices = sorted({item.price for item in left})
        (price,) = rng.choices(prices, [odds[price] for price in prices])
        item = rng.choice([item for item in left if item.price == price])
        left.remove(item)
        total += item.price
        picked.append(item)
    return picked


def make_offer(
    pool: Pool,
    exclude: set[int],
    reach: int | None = None,
    rng: random.Random = _RANDOM,
) -> list[OfferEntry]:
    """OFFER_SIZE random players with 0 to 2 items each, priced to match.

    The more games a player is charged for, the cheaper their items tend to be.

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
        count = rng.randint(0, MAX_ITEMS_PER_OFFER)
        for item in _random_items(pool.items, count, entry["price"], reach, rng):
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
