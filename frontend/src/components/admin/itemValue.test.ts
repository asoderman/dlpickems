import { expect, test } from 'vitest'
import type { Item } from '../../types'
import { itemValue, pointsPerGame, signedPoints } from './itemValue'
import type { Balance } from './types'

const balance = {
  average_stats: { kills: 6, deaths: 5, damage: 20_000 },
  points: { kills: 3, deaths: -1, damage: 1 },
} as Balance

function item(id: number, price: number, multiplier: number): Item {
  const effects = [{ stat: 'kills', multiplier, add_points: 0 }]
  return { id, name: `Item ${id}`, description: '', icon: null, price, effects }
}

test('points per game follow the scoring engine', () => {
  // 6 kills at 3 points, a quarter more; 20k damage, half a point per 1k.
  expect(
    pointsPerGame(
      [
        { stat: 'kills', multiplier: 1.25, add_points: 0 },
        { stat: 'damage', multiplier: 1, add_points: 0.5 },
      ],
      balance,
    ),
  ).toBeCloseTo(4.5 + 10)
})

test.each([
  ['fair', item(1, 800, 1.1), null],
  ['too strong', item(1, 800, 2), 'Strong for its price'],
  ['too weak', item(1, 6400, 1.1), 'Weak for its price'],
  ['useless', item(1, 800, 1), 'Does nothing'],
  ['harmful', item(1, 800, 0.5), 'Costs points'],
])('an item that is %s', (_, changed, warning) => {
  // Its saved version is not one of the others it is compared with.
  const items = [item(1, 800, 9), item(2, 800, 1.1), item(3, 1600, 1.2), item(4, 800, 1.12)]
  expect(itemValue(changed, items, balance).warning).toBe(warning)
})

test('points always have a sign, unless they round to zero', () => {
  expect([2.66, -1, 0.04].map(signedPoints)).toEqual(['+2.7', '−1.0', '0.0'])
})
