import { Link } from 'react-router-dom'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { StatsTable, type StatsColumn } from '../components/StatsTable'
import { formatNumber, formatPercentile, formatRank } from '../format'
import { useFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import type { UserResult } from '../types'

const COLUMNS: StatsColumn<UserResult>[] = [
  {
    header: 'Week',
    render: (row) => (
      <Link to={`/user-teams/${row.user_team_id}`} className="stats-table__row-link results-week">
        <strong>{row.week_name.replace('Week of ', '')}</strong>
        {!row.final && ' (so far)'}
      </Link>
    ),
  },
  { header: 'Points', numeric: true, render: (row) => formatNumber(row.points, 2) },
  {
    header: 'Rank',
    numeric: true,
    render: ({ standing }) =>
      `${formatRank(standing.rank)} of ${formatNumber(standing.drafts)}`,
  },
  {
    header: 'Better than',
    numeric: true,
    render: ({ standing }) =>
      standing.percentile === null ? '—' : formatPercentile(standing.percentile),
  },
]

/** The signed-in user's scored weeks, each linking to its full result. */
export function ResultsPage() {
  const { user, loading, error } = useSession()
  const results = useFetch<UserResult[]>(user === null ? null : '/user-teams/mine')

  if (!loading && error === null && user === null) {
    return (
      <SitePage>
        <h1>Previous results</h1>
        <SignInPrompt>Sign in to see how your drafts did.</SignInPrompt>
      </SitePage>
    )
  }
  return (
    <SitePage error={error ?? results.error} loading={results.data === null}>
      <h1>Previous results</h1>
      {results.data?.length === 0 ? (
        <p>None of your drafts has been scored yet.</p>
      ) : (
        <StatsTable
          caption="Your scored drafts"
          columns={COLUMNS}
          rows={results.data ?? []}
          rowKey={(row) => row.user_team_id}
        />
      )}
    </SitePage>
  )
}
