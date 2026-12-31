import type { Item, StatEffect, StatKey } from '../../types'
import type { Balance } from './types'

/** Scored per 1000; see `HEAVY_STATS` in the backend. */
const HEAVY = new Set([
  'damage',
  'healing',
  'net_worth',
  'objective_damage',
  'jungle_damage',
  'healing_prevented',
  'barrier',
  'damage_mitigated',
  'gun_damage',
  'spirit_damage',
  'melee_damage',
])

/**
 * Points an item adds in an average game, following the scoring engine:
 * units * (base * multiplier + add_points), minus units * base.
 */
export function pointsPerGame(effects: StatEffect[], balance: Balance): number {
  return effects.reduce((sum, effect) => {
    const stat = effect.stat as StatKey
    const units = (balance.average_stats[stat] ?? 0) / (HEAVY.has(stat) ? 1000 : 1)
    const base = balance.points[stat] ?? 0
    return sum + units * (base * (effect.multiplier - 1) + effect.add_points)
  }, 0)
}

export type ItemValue = {
  perGame: number
  /** The same for every 800 souls it costs. */
  perTier: number
  /** Null when nothing stands out. */
  warning: string | null
}

/** How far from the typical item one may be before it is pointed out. */
const OUTLIER = 3

/**
 * What an item is worth for its price, compared with the others. `item` can have
 * unsaved changes.
 */
export function itemValue(
  item: Pick<Item, 'effects' | 'price'> & { id?: number },
  items: Item[],
  balance: Balance,
): ItemValue {
  const perTierOf = (row: Pick<Item, 'effects' | 'price'>) =>
    pointsPerGame(row.effects, balance) / (row.price / 800)
  const perGame = pointsPerGame(item.effects, balance)
  const perTier = perTierOf(item)
  const others = items
    .filter((row) => row.id !== item.id)
    .map(perTierOf)
    .filter((value) => value > 0.005)
    .toSorted((a, b) => a - b)
  const typical = others[Math.floor(others.length / 2)]

  let warning: string | null = null
  if (Math.abs(perGame) < 0.005) {
    warning = 'Does nothing'
  } else if (perGame < 0) {
    warning = 'Costs points'
  } else if (typical !== undefined && perTier > typical * OUTLIER) {
    warning = 'Strong for its price'
  } else if (typical !== undefined && perTier < typical / OUTLIER) {
    warning = 'Weak for its price'
  }
  return { perGame, perTier, warning }
}

/** An average player's points per game without items. */
export function averagePoints(balance: Balance): number {
  return Object.entries(balance.average_stats).reduce(
    (sum, [stat, value]) =>
      sum +
      (value / (HEAVY.has(stat) ? 1000 : 1)) * (balance.points[stat as StatKey] ?? 0),
    0,
  )
}

/** With a sign, e.g. "+2.7". */
export function signedPoints(value: number): string {
  const text = Math.abs(value).toFixed(1)
  return text === '0.0' ? text : `${value > 0 ? '+' : '−'}${text}`
}
