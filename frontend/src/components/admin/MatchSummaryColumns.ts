import type { MatchSummary } from '../../types'
import type { DataTableColumn } from './DataTable'

/**
 * The columns shared by every admin table that lists matches: when it was
 * played, which teams played, the Valve match id, and missing players. Tabs append
 * their own columns after these.
 */
export const matchSummaryColumns: DataTableColumn<MatchSummary>[] = [
  {
    header: 'Date',
    value: (match) => new Date(match.date_played).getTime(),
    render: (match) => new Date(match.date_played).toLocaleString(),
  },
  {
    header: 'Teams',
    value: (match) => `${match.team1_name} vs ${match.team2_name}`,
    searchable: true,
    render: (match) => `${match.team1_name} vs ${match.team2_name}`,
  },
  {
    header: 'Valve id',
    value: (match) => match.valve_match_id,
    searchable: true,
    render: (match) => match.valve_match_id ?? '—',
  },
  {
    header: 'Unknown players',
    value: (match) => match.unmatched_accounts,
    render: (match) =>
      match.unmatched_accounts === 0 ? '—' : `${match.unmatched_accounts} (incomplete)`,
  },
]
