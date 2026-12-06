import type { MatchSummary } from '../../types'
import type { AdminTableColumn } from './AdminTable'

/**
 * The columns shared by every admin table that lists matches: when it was
 * played, which teams played, and the Valve match id. Tabs append their own
 * action column (View / Remove) after these.
 */
export const matchSummaryColumns: AdminTableColumn<MatchSummary>[] = [
  {
    header: 'Date',
    render: (match) => new Date(match.date_played).toLocaleString(),
  },
  {
    header: 'Teams',
    render: (match) => `${match.team1_name} vs ${match.team2_name}`,
  },
  {
    header: 'Valve id',
    render: (match) => match.valve_match_id ?? '—',
  },
]
