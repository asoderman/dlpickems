import { describe, expect, test } from 'vitest'
import { describeEffect, formatPoints, summarizeEffect } from './itemEffects'
import type { ScoringScheme } from './types'

const scheme = {
  points: { kills: 3, deaths: -1, damage: 1 },
} as ScoringScheme

test.each([
  [2.5, '2.5'],
  [1.005, '1'],
  [0.126, '0.13'],
  [-1, '−1'],
  [-0.001, '0'],
])('formatPoints(%d) is %s', (value, text) => {
  expect(formatPoints(value)).toBe(text)
})

describe('describeEffect', () => {
  test('a multiplier raises what the stat is worth', () => {
    const effect = { stat: 'kills', multiplier: 1.25, add_points: 0 }
    expect(describeEffect(effect, scheme)).toMatchObject({
      multiplierText: '+25%',
      addText: null,
      base: 3,
      effective: 3.75,
      direction: 'up',
    })
  })

  test('more of a stat that costs points is worse', () => {
    const effect = { stat: 'deaths', multiplier: 1.5, add_points: 0 }
    expect(describeEffect(effect, scheme).direction).toBe('down')
    // Without a scheme there is no telling that deaths cost points.
    expect(describeEffect(effect).direction).toBe('up')
  })

  test('a multiplier and points can cancel out', () => {
    const effect = { stat: 'damage', multiplier: 0.9, add_points: 0.1 }
    expect(describeEffect(effect, scheme).direction).toBe('none')
  })
})

test.each([
  [{ stat: 'damage', multiplier: 1.25, add_points: 0 }, 'Damage +25%'],
  [{ stat: 'deaths', multiplier: 1, add_points: -1 }, '−1 pt per Death'],
  [{ stat: 'net_worth', multiplier: 0.9, add_points: 2 }, 'Net Worth −10%, +2 pts per 1k Net Worth'],
  [{ stat: 'healing', multiplier: 1, add_points: 0 }, 'Healing unchanged'],
])('summarizeEffect(%o) is %s', (effect, text) => {
  expect(summarizeEffect(effect)).toBe(text)
})
