"""Made-up drafts to compare a demo draft with. Nothing is stored."""

import random
from functools import lru_cache

from dl_fantasy.models import Item
from dl_fantasy.services.draft.offers import (
    MIN_PRICE,
    Pool,
    make_offer,
    random_fill,
)
from dl_fantasy.services.draft.user_teams import MAX_TEAM_SIZE

# Enough that another sample would give nearly the same percentile.
SAMPLE_SIZE = 500


def simulate_draft(
    pool: Pool, budget: int, rng: random.Random
) -> list[tuple[int, list[int]]]:
    """The players and item ids of someone who picks at random.

    They never re-roll or sell. Without souls for another pick, the empty places are
    filled for free, as in a real draft. The pool must have no unknown qualifiers.
    """
    souls = budget
    lineup: list[tuple[int, list[int]]] = []
    drafted: set[int] = set()
    while len(lineup) < MAX_TEAM_SIZE:
        offer = make_offer(pool, drafted, souls, rng) if souls >= MIN_PRICE else []
        picks = (
            [rng.choice(offer)]
            if offer
            else random_fill(pool, drafted, MAX_TEAM_SIZE - len(lineup), rng)
        )
        for entry in picks:
            if entry["player_id"] is not None:
                souls -= entry["price"]
                drafted.add(entry["player_id"])
                lineup.append((entry["player_id"], entry["item_ids"]))
        if not offer:
            break
    return lineup


# A few weeks, each with its latest prices. Simulating takes most of the time of
# scoring a demo. Everything the drafts depend on is an argument, so a change to any
# of it makes new ones.
@lru_cache(maxsize=16)
def _sample(
    prices: tuple[tuple[int, int], ...],
    item_prices: tuple[tuple[int, int], ...],
    budget: int,
    seed: int,
) -> list[list[tuple[int, list[int]]]]:
    # Not the caller's items: those belong to a database session.
    items = [Item(id=item_id, price=price) for item_id, price in item_prices]
    pool = Pool(prices=dict(prices), qualifiers={}, items=items)
    rng = random.Random(seed)
    return [simulate_draft(pool, budget, rng) for _ in range(SAMPLE_SIZE)]


def sample(pool: Pool, budget: int, seed: int) -> list[list[tuple[int, list[Item]]]]:
    """The same drafts every time for the same seed, players, items and budget."""
    drafts = _sample(
        tuple(pool.prices.items()),
        tuple((item.id, item.price) for item in pool.items),
        budget,
        seed,
    )
    # With the current items, whose effects may have changed since.
    items = {item.id: item for item in pool.items}
    return [
        [(player_id, [items[id_] for id_ in item_ids]) for player_id, item_ids in draft]
        for draft in drafts
    ]
