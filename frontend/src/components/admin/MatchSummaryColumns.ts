import type { MatchSummary } from '../../types'
import type { AdminTableColumn } from './AdminTable'

/**
 * The columns shared by every admin table that lists matches: when it was
 * played, which teams played, the Valve match id, and missing players. Tabs append their own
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
  {
    header: 'Unknown players',
    render: (match) =>
      match.unmatched_accounts === 0 ? '—' : `${match.unmatched_accounts} (incomplete)`,
  },
]
