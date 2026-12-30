import { useState } from 'react'
import type { Player } from '../../types'
import { AdminTable } from './AdminTable'
import { SyncStep } from './SyncStep'
import { formatTime } from './time'
import type { Suggestion } from './types'

const ROSTER_MOVES = 'https://www.deadfrag.com/roster-events'

type SuggestionListProps = {
  suggestions: Suggestion[]
  players: Player[]
  onRefreshed: () => Promise<unknown>
  onApprove: (
    suggestion: Suggestion,
    choice: { player_id?: number; new_player_name?: string },
  ) => void
  onReject: (suggestion: Suggestion) => void
}

/** Account links and roster changes the sync worked out from lineups. */
export function SuggestionList({
  suggestions,
  players,
  onRefreshed,
  onApprove,
  onReject,
}: SuggestionListProps) {
  const accounts = suggestions.filter((row) => row.kind === 'account')
  const rosters = suggestions.filter((row) => row.kind === 'roster')

  return (
    <>
      <div className="admin-card">
        <h3>Unknown Steam accounts</h3>
        <SyncStep step="accounts" label="Suggest accounts" onDone={onRefreshed}>
          Lists unlinked accounts that keep playing with a team in the matches found so
          far.
        </SyncStep>
        {accounts.length === 0 ? (
          <p className="admin-hint">None waiting.</p>
        ) : (
          <AdminTable
            columns={[
              {
                header: 'Steam name',
                render: (row) => (
                  <a
                    href={`https://statlocker.gg/profile/${row.account_id}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {row.steam_name || row.account_id}
                  </a>
                ),
              },
              {
                header: 'Plays with',
                render: (row) => `${row.team_name ?? 'deleted team'} (${row.games} games)`,
              },
              {
                header: 'Link to',
                render: (row) => (
                  <LinkAccount
                    suggestion={row}
                    players={players}
                    onApprove={(choice) => onApprove(row, choice)}
                  />
                ),
              },
              {
                header: '',
                render: (row) => (
                  <button type="button" onClick={() => onReject(row)}>
                    Reject
                  </button>
                ),
              },
            ]}
            rows={accounts}
            rowKey={(row) => row.id}
          />
        )}

      </div>

      <div className="admin-card">
        <h3>Roster changes</h3>
        <SyncStep step="rosters" label="Suggest roster changes" onDone={onRefreshed}>
          Compares recent lineups with the saved rosters. Link accounts first for better
          results.
        </SyncStep>
        <p>
          <a href={ROSTER_MOVES} target="_blank" rel="noreferrer">
            Check roster moves on Deadfrag
          </a>
        </p>
        {rosters.length === 0 ? (
          <p className="admin-hint">None waiting.</p>
        ) : (
          <AdminTable
            columns={[
              { header: 'Player', render: (row) => row.player_name },
              {
                header: 'Change',
                render: (row) =>
                  `${row.team_name ?? 'No team'} → ${row.to_team_name ?? 'No team'}`,
              },
              {
                header: 'From',
                render: (row) =>
                  row.effective_at === null ? '—' : formatTime(row.effective_at),
              },
              { header: 'Why', render: (row) => row.reason },
              {
                header: '',
                render: (row) => (
                  <span className="admin-assign">
                    <button type="button" onClick={() => onApprove(row, {})}>
                      Approve
                    </button>
                    <button type="button" onClick={() => onReject(row)}>
                      Reject
                    </button>
                  </span>
                ),
              },
            ]}
            rows={rosters}
            rowKey={(row) => row.id}
          />
        )}
      </div>
    </>
  )
}

function LinkAccount({
  suggestion,
  players,
  onApprove,
}: {
  suggestion: Suggestion
  players: Player[]
  onApprove: (choice: { player_id?: number; new_player_name?: string }) => void
}) {
  const [playerId, setPlayerId] = useState(
    suggestion.player_id === null ? '' : String(suggestion.player_id),
  )
  const [newName, setNewName] = useState('')
  // Teammates first: they are the likely answer.
  const ordered = players.toSorted(
    (a, b) =>
      Number(b.team_id === suggestion.team_id) -
        Number(a.team_id === suggestion.team_id) || a.name.localeCompare(b.name),
  )

  return (
    <span className="admin-assign">
      <select
        aria-label="Player"
        value={playerId}
        onChange={(e) => setPlayerId(e.target.value)}
      >
        <option value="">New player…</option>
        {ordered.map((player) => (
          <option key={player.id} value={player.id}>
            {player.name}
          </option>
        ))}
      </select>
      {playerId === '' && (
        <input
          aria-label="New player name"
          placeholder="Name"
          maxLength={32}
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
        />
      )}
      <button
        type="button"
        disabled={playerId === '' && newName.trim() === ''}
        onClick={() =>
          onApprove(
            playerId === ''
              ? { new_player_name: newName.trim() }
              : { player_id: Number(playerId) },
          )
        }
      >
        Link
      </button>
    </span>
  )
}
