import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { Match, MatchSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminTable } from './AdminTable'
import { AdminStatusMessage } from './AdminStatusMessage'
import { readError, type AdminStatus } from './error'

/**
 * Admin tab for matches: import a match by Valve id and inspect its stats,
 * or view stats for already-imported matches.
 */
export function ManageMatchesTab() {
  const matches = useListFetch<MatchSummary[]>('/matches')

  const [matchId, setMatchId] = useState('')
  const [importStatus, setImportStatus] = useState<AdminStatus | null>(null)
  const [viewed, setViewed] = useState<Match | null>(null)

  async function importMatch() {
    if (matchId === '') {
      return
    }
    const response = await fetch('/matches/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ match_id: Number(matchId) }),
    })
    if (response.ok) {
      const match = (await response.json()) as Match
      setViewed(match)
      setImportStatus({ kind: 'ok', text: `Imported match ${match.valve_match_id}` })
      setMatchId('')
      await matches.reload()
    } else {
      setImportStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function viewMatch(id: number) {
    const response = await fetch(`/matches/${id}`)
    if (response.ok) {
      setViewed((await response.json()) as Match)
    } else {
      setImportStatus({ kind: 'error', text: await readError(response) })
    }
  }

  const statsColumns = [
    { header: 'Player', render: (stats: Match['player_stats'][number]) => stats.player_name },
    { header: 'Kills', render: (stats: Match['player_stats'][number]) => stats.kills },
    { header: 'Deaths', render: (stats: Match['player_stats'][number]) => stats.deaths },
    { header: 'Assists', render: (stats: Match['player_stats'][number]) => stats.assists },
    {
      header: 'Player dmg',
      render: (stats: Match['player_stats'][number]) => stats.player_damage,
    },
    { header: 'Healing', render: (stats: Match['player_stats'][number]) => stats.healing },
  ]

  return (
    <section>
      <h2>Matches</h2>
      <div className="admin-row">
        <AdminField
          label="Match id (Valve match id)"
          value={matchId}
          onChange={setMatchId}
          type="number"
        />
        <button type="button" onClick={() => void importMatch()}>
          Import
        </button>
      </div>
      <AdminStatusMessage status={importStatus} />

      {viewed !== null && (
        <div>
          <h3>
            {viewed.team1_name} vs {viewed.team2_name}
          </h3>
          <AdminTable
            columns={statsColumns}
            rows={viewed.player_stats}
            rowKey={(stats) => stats.id}
          />
        </div>
      )}

      <h3>Imported matches</h3>
      <AdminTable
        columns={[
          {
            header: 'Date',
            render: (match: MatchSummary) => new Date(match.date_played).toLocaleString(),
          },
          {
            header: 'Teams',
            render: (match: MatchSummary) => `${match.team1_name} vs ${match.team2_name}`,
          },
          {
            header: 'Valve id',
            render: (match: MatchSummary) => match.valve_match_id ?? '—',
          },
          {
            header: '',
            render: (match: MatchSummary) => (
              <button type="button" onClick={() => void viewMatch(match.id)}>
                View
              </button>
            ),
          },
        ]}
        rows={matches.data ?? []}
        rowKey={(match) => match.id}
      />
    </section>
  )
}
