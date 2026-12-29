import type { MatchSummary } from './types'

/** Whether a team won one of its matches; null when the result is unknown. */
export function wonBy(match: MatchSummary, teamId: number): boolean | null {
  if (match.winner === null) {
    return null
  }
  return (match.winner === 1 ? match.team1_id : match.team2_id) === teamId
}

/** "3 – 1" from a list of results, leaving out unknown ones. */
export function formatRecord(results: (boolean | null)[]): string {
  const wins = results.filter((won) => won === true).length
  const losses = results.filter((won) => won === false).length
  return `${wins} – ${losses}`
}
