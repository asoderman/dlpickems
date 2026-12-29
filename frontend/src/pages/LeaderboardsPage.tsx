import { useState } from 'react'
import { SitePage } from '../components/SitePage'
import { StatsTable, type StatsColumn } from '../components/StatsTable'
import { formatNumber } from '../format'
import { SAMPLE_LEADERBOARDS } from '../sampleLeaderboard'
import type { LeaderboardRow } from '../types'

type RankedRow = LeaderboardRow & { rank: number }

const COLUMNS: StatsColumn<RankedRow>[] = [
  {
    header: 'Rank',
    render: (row) => (
      <span className="rank" data-rank={row.rank}>
        {row.rank}
      </span>
    ),
  },
  // TODO: link to /user-teams/:id once the rows are real teams.
  { header: 'Team', render: (row) => <strong>{row.team_name}</strong> },
  { header: 'Owner', render: (row) => row.username },
  { header: 'Points', numeric: true, render: (row) => formatNumber(row.points, 2) },
]

/** Best first; teams with equal points share a rank. */
function ranked(rows: LeaderboardRow[]): RankedRow[] {
  return rows
    .toSorted((a, b) => b.points - a.points)
    .map((row) => ({
      ...row,
      rank: 1 + rows.filter((other) => other.points > row.points).length,
    }))
}

/** Every tournament's points added up per team. */
function overall(boards: { rows: LeaderboardRow[] }[]): LeaderboardRow[] {
  const totals = new Map<number, LeaderboardRow>()
  for (const row of boards.flatMap((board) => board.rows)) {
    const points = (totals.get(row.id)?.points ?? 0) + row.points
    totals.set(row.id, { ...row, points })
  }
  return [...totals.values()]
}

/** TODO: only the look is finished; the standings are sample data. */
export function LeaderboardsPage() {
  const [tournament, setTournament] = useState('')
  const board = SAMPLE_LEADERBOARDS.find(({ name }) => name === tournament)
  const rows = board?.rows ?? overall(SAMPLE_LEADERBOARDS)

  return (
    <SitePage>
      <h1>Leaderboards</h1>
      <p className="notice">Sample data: these teams and points are made up.</p>
      <div className="filters">
        <label>
          Tournament
          <select
            value={tournament}
            onChange={(event) => setTournament(event.target.value)}
          >
            <option value="">All tournaments</option>
            {SAMPLE_LEADERBOARDS.map(({ name }) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
      </div>
      <StatsTable
        caption="Standings"
        columns={COLUMNS}
        rows={ranked(rows)}
        rowKey={(row) => row.id}
      />
    </SitePage>
  )
}
