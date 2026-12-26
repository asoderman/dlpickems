import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { Match, MatchSummary, ParticipantAssign, Player } from '../../types'
import { AdminField } from './AdminField'
import { AdminTable } from './AdminTable'
import { AdminStatusMessage } from './AdminStatusMessage'
import { readError, type AdminStatus } from './error'
import { matchSummaryColumns } from './MatchSummaryColumns'
import { ParticipantTable } from './ParticipantTable'
import { errorStatus, send } from './request'

/**
 * Admin tab for matches: import a match by Valve id and inspect its stats,
 * or view stats for already-imported matches.
 */
export function ManageMatchesTab() {
  const matches = useListFetch<MatchSummary[]>('/matches')
  const players = useListFetch<Player[]>('/players')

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

  async function assign(match: Match, accountId: number, choice: ParticipantAssign) {
    try {
      setViewed(
        await send<Match>('PUT', `/matches/${match.id}/participants/${accountId}`, choice),
      )
      setImportStatus({ kind: 'ok', text: 'Player updated' })
      await matches.reload()
    } catch (error) {
      setImportStatus(errorStatus(error))
    }
  }

  const statsColumns = [
    { header: 'Player', render: (stats: Match['player_stats'][number]) => stats.player_name },
    { header: 'Kills', render: (stats: Match['player_stats'][number]) => stats.kills },
    { header: 'Deaths', render: (stats: Match['player_stats'][number]) => stats.deaths },
    { header: 'Assists', render: (stats: Match['player_stats'][number]) => stats.assists },
    { header: 'Player dmg', render: (stats: Match['player_stats'][number]) => stats.player_damage },
    { header: 'Healing', render: (stats: Match['player_stats'][number]) => stats.healing },
    { header: 'Net worth', render: (stats: Match['player_stats'][number]) => stats.net_worth },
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
          {[0, 1].map((side) => (
            <div key={side}>
              <h4>{side === 0 ? viewed.team1_name : viewed.team2_name} accounts</h4>
              <ParticipantTable
                participants={viewed.participants.filter((row) => row.side === side)}
                players={players.data ?? []}
                onAssign={(accountId, choice) => void assign(viewed, accountId, choice)}
              />
            </div>
          ))}
        </div>
      )}

      <h3>Imported matches</h3>
      <AdminTable
        columns={[
          ...matchSummaryColumns,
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
