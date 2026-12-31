"""How drafts compare with others, and what their items added."""

import random
from datetime import date
from itertools import permutations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Item,
    ItemEffect,
    ScoringScheme,
    Stat,
    User,
    UserScore,
    UserTeam,
    Week,
)
from dl_fantasy.services import results, scoring, weeks
from dl_fantasy.services.draft import offers, simulate

SCHEME = ScoringScheme(name="Test", points={"kills": 3, "deaths": -2, "damage": 1})
RAW = {"kills": 10, "deaths": 4, "damage": 20_000}


def _item(id_: int, *effects: tuple[Stat, float, float], price: int = 800) -> Item:
    return Item(
        id=id_,
        name=f"Item {id_}",
        price=price,
        effects=[
            ItemEffect(stat=stat, multiplier=multiplier, add_points=add)
            for stat, multiplier, add in effects
        ],
    )


def _total(items: list[Item]) -> float:
    modifiers = scoring.resolve_modifiers(items)
    return sum(scoring.per_stat_points(RAW, SCHEME, modifiers).values())


def test_one_item_gets_everything_it_changed():
    item = _item(1, (Stat.KILLS, 2.0, 1.0))
    # 30 points doubled, and one more for each of 10 kills.
    assert scoring.item_contributions(RAW, SCHEME, [item]) == [40]


def test_an_item_can_cost_points():
    item = _item(1, (Stat.DEATHS, 2.0, 0.0), (Stat.KILLS, 1.0, 0.5))
    assert scoring.item_contributions(RAW, SCHEME, [item]) == [-8 + 5]


def test_items_on_the_same_stat_share_what_they_do_together():
    double, triple = _item(1, (Stat.KILLS, 2.0, 0.0)), _item(2, (Stat.KILLS, 3.0, 0.0))
    # 30 becomes 180. Doubling first adds 30, or last 90; tripling adds 120 or 60.
    assert scoring.item_contributions(RAW, SCHEME, [double, triple]) == [60, 90]


def test_shares_are_the_average_over_every_order():
    items = [
        _item(1, (Stat.KILLS, 2.0, 0.0), (Stat.DEATHS, 0.5, 1.0)),
        _item(2, (Stat.KILLS, 0.0, 2.0)),
        _item(3, (Stat.KILLS, 1.5, -1.0), (Stat.DAMAGE, 1.25, 0.0)),
        _item(4),
    ]
    added = dict.fromkeys((item.id for item in items), 0.0)
    orders = list(permutations(items))
    for order in orders:
        for index, item in enumerate(order):
            before, after = list(order[:index]), list(order[: index + 1])
            added[item.id] += (_total(after) - _total(before)) / len(orders)

    points = scoring.item_contributions(RAW, SCHEME, items)

    assert points == pytest.approx(list(added.values()))
    assert sum(points) == pytest.approx(_total(items) - _total([]))


def test_percentile():
    assert results.percentile(5, []) is None
    assert results.percentile(5, [1, 2, 3]) == 100
    assert results.percentile(0, [1, 2, 3]) == 0
    assert results.percentile(2, [1, 2, 3]) == 50
    assert results.percentile(2, [2, 2]) == 50


def test_simulated_drafts_stay_within_the_budget():
    items = [_item(1), _item(2, price=6400)]
    prices = {id_: 800 * (1 + id_ % 5) for id_ in range(1, 41)}
    pool = offers.Pool(prices=prices, qualifiers={}, items=items)
    for budget in (0, 800, 5_000, 24_000):
        for lineup in simulate.sample(pool, budget, seed=1):
            assert len({player_id for player_id, _ in lineup}) == 6
            # Items are never free here, so whoever has one was paid for.
            paid = sum(
                prices[player_id] + sum(item.price for item in had)
                for player_id, had in lineup
                if had
            )
            assert paid <= budget
    assert simulate.sample(pool, 24_000, 1) == simulate.sample(pool, 24_000, 1)
    assert simulate.sample(pool, 24_000, 1) != simulate.sample(pool, 24_000, 2)


def test_simulated_drafts_are_kept_until_something_changes():
    def sample(prices: dict[int, int], items: list[Item], budget: int = 24_000):
        pool = offers.Pool(prices=prices, qualifiers={}, items=items)
        return simulate.sample(pool, budget, seed=1)

    def ids(drafts: list[list[tuple[int, list[Item]]]]):
        return [[(p, [item.id for item in had]) for p, had in d] for d in drafts]

    def misses() -> int:
        return simulate._sample.cache_info().misses

    simulate._sample.cache_clear()
    prices = dict.fromkeys(range(1, 31), 4_000)
    first = sample(prices, [_item(1)])

    # Same prices, new effects: the same drafts, with the item as it is now.
    changed = _item(1, (Stat.KILLS, 2.0, 0.0))
    again = sample(prices, [changed])
    assert (ids(again), misses()) == (ids(first), 1)
    assert all(item is changed for d in again for _, had in d for item in had)

    assert ids(sample({**prices, 1: 800}, [_item(1)])) != ids(first)
    assert ids(sample(prices, [_item(1, price=6400)])) != ids(first)
    assert ids(sample(prices, [_item(1)], budget=10_000)) != ids(first)
    assert misses() == 4


def test_simulated_drafts_with_too_few_players():
    pool = offers.Pool(prices={1: 800, 2: 800}, qualifiers={}, items=[])
    lineup = simulate.simulate_draft(pool, 24_000, random.Random(1))
    assert sorted(player_id for player_id, _ in lineup) == [1, 2]


def test_ties_share_a_rank_and_weeks_are_separate(db: Session):
    scheme = ScoringScheme(name="Test", points={})
    one, two = (
        Week(starts_on=date(2027, 1, day), budget=24_000, closed=True)
        for day in (4, 11)
    )
    users = [User(steam_id=str(n), display_name=str(n)) for n in range(4)]
    db.add_all([scheme, one, two, *users])
    db.flush()
    teams: list[UserTeam] = []
    for week, user, total in [
        (one, users[0], 90.0),
        (one, users[1], 50.0),
        (one, users[2], 50.0),
        (one, users[3], 10.0),
        (two, users[0], 5.0),
    ]:
        team = UserTeam(name="T", user_id=user.id, week_id=week.id, souls=0)
        team.score = UserScore(scoring_scheme_id=scheme.id, total=total, breakdown={})
        teams.append(team)
    db.add_all(teams)
    db.flush()

    places = results.standings(db, {one.id, two.id})

    assert [(places[t.id].rank, places[t.id].drafts) for t in teams] == [
        (1, 4),
        (2, 4),
        (2, 4),
        (4, 4),
        (1, 1),
    ]
    assert [places[t.id].percentile for t in teams] == [100, 50, 50, 0, None]
    assert results.standings(db, set()) == {}


def test_no_results_yet(user_client: TestClient):
    assert user_client.get("/api/user-teams/mine").json() == []


def test_budget_without_a_week(db: Session):
    assert weeks.budget(db, weeks.now()) == 24_000
