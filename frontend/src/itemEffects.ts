import type { ScoringScheme, StatEffect, StatKey } from './types'

/**
 * Describes item effects in words, following the backend scoring engine
 * (dl_fantasy/services/scoring.py):
 *
 *   point_value = scheme.points[stat] * multiplier + add_points
 *
 * Stats with large values, such as damage, are scored per 1k; others per unit.
 */

const STAT_LABELS: Record<StatKey, string> = {
  kills: 'Kills',
  deaths: 'Deaths',
  assists: 'Assists',
  damage: 'Damage',
  healing: 'Healing',
  net_worth: 'Net Worth',
  objective_damage: 'Objective Damage',
  jungle_damage: 'Jungle Damage',
  denies: 'Denies',
  melee_kills: 'Melee Kills',
  ability_kills: 'Ability Kills',
  healing_prevented: 'Healing Prevented',
  barrier: 'Barrier',
  damage_mitigated: 'Damage Mitigated',
  gun_damage: 'Gun Damage',
  spirit_damage: 'Spirit Damage',
  melee_damage: 'Melee Damage',
}

export const STAT_KEYS = Object.keys(STAT_LABELS) as StatKey[]

/** The stats every result shows. The others only matter with an item for them. */
const MAIN_STATS = new Set([
  'kills',
  'deaths',
  'assists',
  'damage',
  'healing',
  'net_worth',
])

/** Whether to show a stat in a result, given the points it brought. */
export function isShownStat(stat: string, points: number): boolean {
  return MAIN_STATS.has(stat) || points !== 0
}

/** Unit a stat is scored per, e.g. "Kill" or "1k Damage". */
const STAT_UNITS: Record<StatKey, string> = {
  kills: 'Kill',
  deaths: 'Death',
  assists: 'Assist',
  damage: '1k Damage',
  healing: '1k Healing',
  net_worth: '1k Net Worth',
  objective_damage: '1k Objective Damage',
  jungle_damage: '1k Jungle Damage',
  denies: 'Deny',
  melee_kills: 'Melee Kill',
  ability_kills: 'Ability Kill',
  healing_prevented: '1k Healing Prevented',
  barrier: '1k Barrier',
  damage_mitigated: '1k Damage Mitigated',
  gun_damage: '1k Gun Damage',
  spirit_damage: '1k Spirit Damage',
  melee_damage: '1k Melee Damage',
}

function isStatKey(stat: string): stat is StatKey {
  return stat in STAT_LABELS
}

export function statLabel(stat: string): string {
  return isStatKey(stat) ? STAT_LABELS[stat] : stat
}

export function statUnit(stat: string): string {
  return isStatKey(stat) ? STAT_UNITS[stat] : stat
}

/** Up to two decimals, without trailing zeros; a real minus sign. */
export function formatPoints(value: number): string {
  const rounded = Math.round(value * 100) / 100
  return String(Object.is(rounded, -0) ? 0 : rounded).replace('-', '−')
}

function signed(value: number): string {
  return value > 0 ? `+${formatPoints(value)}` : formatPoints(value)
}

export type EffectDescription = {
  stat: string
  label: string
  /** e.g. "+25%" or "−10%"; null when the multiplier is 1. */
  multiplierText: string | null
  /** e.g. "+1 pt" or "−1 pt"; null when there are no flat points. */
  addText: string | null
  /** Unit the values are per, e.g. "Kill" or "1k Damage". */
  unit: string
  /** The scheme's point value for the stat, when a scheme is known. */
  base: number | null
  /** The point value with this item, when a scheme is known. */
  effective: number | null
  /** Whether the effect earns the player more points (or fewer). */
  direction: 'up' | 'down' | 'none'
}

export function describeEffect(
  effect: StatEffect,
  scheme?: ScoringScheme | null,
): EffectDescription {
  const multiplierPct = Math.round((effect.multiplier - 1) * 1000) / 10
  const multiplierText =
    multiplierPct === 0 ? null : `${signed(multiplierPct)}%`
  const addText =
    effect.add_points === 0
      ? null
      : `${signed(effect.add_points)} ${Math.abs(effect.add_points) === 1 ? 'pt' : 'pts'}`

  const base =
    scheme && isStatKey(effect.stat) ? (scheme.points[effect.stat] ?? 0) : null
  const effective =
    base === null ? null : base * effect.multiplier + effect.add_points

  // Without a scheme, judge by the modifiers alone; a multiplier on a
  // negative base (e.g. deaths) lowers the score, which only the scheme shows.
  const delta =
    base !== null && effective !== null
      ? effective - base
      : effect.multiplier - 1 + effect.add_points
  const direction = delta > 1e-9 ? 'up' : delta < -1e-9 ? 'down' : 'none'

  return {
    stat: effect.stat,
    label: statLabel(effect.stat),
    multiplierText,
    addText,
    unit: statUnit(effect.stat),
    base,
    effective,
    direction,
  }
}

/** One-line summary, e.g. "Damage +25%, −1 pt per Death". */
export function summarizeEffect(effect: StatEffect): string {
  const d = describeEffect(effect)
  const parts = [
    d.multiplierText && `${d.label} ${d.multiplierText}`,
    d.addText && `${d.addText} per ${d.unit}`,
  ].filter(Boolean)
  return parts.length > 0 ? parts.join(', ') : `${d.label} unchanged`
}
