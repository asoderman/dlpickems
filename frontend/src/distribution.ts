/** How scores are spread, for drawing them as a curve. */

/** With fewer scores, a curve would show more than is known. */
export const MIN_SCORES = 5
const STEPS = 120
/** The narrowest bell, as a share of the axis; narrower ones fall between the steps. */
const MIN_WIDTH = 1 / 50

export type Distribution = {
  /** What the horizontal axis runs from and to. */
  min: number
  max: number
  /** Evenly spaced from `min` to `max`; the highest is 1. */
  curve: { score: number; height: number }[]
  /** The curve's height at any score. */
  heightAt: (score: number) => number
}

function quantile(sorted: number[], share: number): number {
  const place = (sorted.length - 1) * share
  const below = Math.floor(place)
  const above = Math.min(below + 1, sorted.length - 1)
  return sorted[below] + (sorted[above] - sorted[below]) * (place - below)
}

/** How far each score is smoothed out: Silverman's rule of thumb. */
function bandwidth(sorted: number[]): number {
  const mean = sorted.reduce((sum, score) => sum + score, 0) / sorted.length
  const variance =
    sorted.reduce((sum, score) => sum + (score - mean) ** 2, 0) / (sorted.length - 1)
  const deviation = Math.sqrt(variance)
  const middle = (quantile(sorted, 0.75) - quantile(sorted, 0.25)) / 1.34
  // The middle half can be all the same score while the rest is not.
  const spread = middle > 0 ? Math.min(deviation, middle) : deviation
  return 0.9 * spread * sorted.length ** -0.2
}

/**
 * The scores as a smooth curve: a small bell around each of them, added up. It has the
 * real shape of the scores, also when that is not a neat bell. The axis has room for
 * `own`. Null when there are too few scores, or they are all the same.
 */
export function distribute(scores: number[], own: number): Distribution | null {
  if (scores.length < MIN_SCORES) {
    return null
  }
  const sorted = [...scores].sort((a, b) => a - b)
  if (sorted[0] === sorted[sorted.length - 1]) {
    return null
  }
  const lowest = Math.min(sorted[0], own)
  const highest = Math.max(sorted[sorted.length - 1], own)
  const width = Math.max(bandwidth(sorted), (highest - lowest) * MIN_WIDTH)
  const low = lowest - 3 * width
  // Without scores below zero, neither has the axis.
  const min = lowest >= 0 ? Math.max(0, low) : low
  const max = highest + 3 * width

  const density = (score: number) =>
    sorted.reduce((sum, other) => sum + Math.exp(-(((score - other) / width) ** 2) / 2), 0)
  const points = Array.from({ length: STEPS + 1 }, (_, step) => {
    const score = min + ((max - min) * step) / STEPS
    return { score, density: density(score) }
  })
  const peak = Math.max(density(own), ...points.map((point) => point.density))
  return {
    min,
    max,
    curve: points.map((point) => ({ score: point.score, height: point.density / peak })),
    heightAt: (score) => density(score) / peak,
  }
}

/** The share of `scores` below this one, 0 to 100; ties count half, as on the server. */
export function shareBelow(scores: number[], score: number): number {
  const below = scores.filter((other) => other < score).length
  const tied = scores.filter((other) => other === score).length
  return (100 * (below + tied / 2)) / scores.length
}

/** About four round numbers between `min` and `max`. */
export function axisTicks(min: number, max: number): number[] {
  const rough = (max - min) / 4
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough) ?? rough
  const ticks: number[] = []
  for (let n = Math.ceil(min / step); n * step <= max; n++) {
    ticks.push(n * step)
  }
  return ticks
}
