import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SitePage } from '../components/SitePage'
import { StatsTable, type StatsColumn } from '../components/StatsTable'
import { formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import type { Leaderboard, LeaderboardRow } from '../types'

const COLUMNS: StatsColumn<LeaderboardRow>[] = [
  {
    header: 'Rank',
    render: (row) => (
      <span className="rank" data-rank={row.rank}>
        {row.rank}
      </span>
    ),
  },
  {
    header: 'Drafted by',
    render: (row) => {
      const name = <strong>{row.user_name ?? 'Unknown'}</strong>
      return row.user_team_id === null ? (
        name
      ) : (
        <Link to={`/user-teams/${row.user_team_id}`} className="stats-table__row-link">
          {name}
        </Link>
      )
    },
  },
  { header: 'Points', numeric: true, render: (row) => formatNumber(row.points, 2) },
]

export function LeaderboardsPage() {
  const [week, setWeek] = useState('')
  const { data, error } = useFetch<Leaderboard>(
    week === '' ? '/leaderboards' : `/leaderboards?week_id=${week}`,
  )
  // Keeps the menu's options while another week loads.
  const [weeks, setWeeks] = useState<Leaderboard['weeks']>([])
  if (data !== null && data.weeks !== weeks) {
    setWeeks(data.weeks)
  }

  return (
    <SitePage error={error}>
      <h1>Leaderboards</h1>
      <div className="filters">
        <label>
          Week
          <select value={week} onChange={(event) => setWeek(event.target.value)}>
            <option value="">All weeks</option>
            {weeks.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {data === null ? (
        <p>Loading…</p>
      ) : data.rows.length === 0 ? (
        <p>No week has been scored yet.</p>
      ) : (
        <>
          {data.mine !== null && (
            <section className="leaderboard-mine">
              <h2>You</h2>
              <StatsTable
                caption="Your place"
                columns={COLUMNS}
                rows={[data.mine]}
                rowKey={(row) => row.user_id}
              />
            </section>
          )}
          <h2>Everyone</h2>
          <StatsTable
            caption="Standings"
            columns={COLUMNS}
            rows={data.rows}
            rowKey={(row) => row.user_id}
          />
          {data.total > data.rows.length && (
            <p>
              The top {data.rows.length} of {formatNumber(data.total)}.
            </p>
          )}
        </>
      )}
    </SitePage>
  )
}
