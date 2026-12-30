import { useState } from 'react'
import type { MatchParticipant, Player } from '../../types'
import { AdminTable } from './AdminTable'
import type { ParticipantAssign } from './types'

type ParticipantTableProps = {
  participants: MatchParticipant[]
  players: Player[]
  onAssign: (accountId: number, choice: ParticipantAssign) => void
}

/**
 * Every account on one side of a match. An unknown account shows its hero and
 * score, so an admin can find who played it on Deadfrag and pick that player.
 */
export function ParticipantTable({
  participants,
  players,
  onAssign,
}: ParticipantTableProps) {
  return (
    <AdminTable
      columns={[
        { header: 'Hero', render: (row) => row.hero ?? '—' },
        {
          header: 'Player',
          render: (row) =>
            row.player_id === null ? (
              <AssignPlayer
                players={players}
                onAssign={(choice) => onAssign(row.account_id, choice)}
              />
            ) : (
              <>
                {row.player_name}
                {row.manual && (
                  <>
                    {' '}
                    <span className="admin-muted">(this match only)</span>{' '}
                    <button
                      type="button"
                      onClick={() => onAssign(row.account_id, { player_id: null })}
                    >
                      Undo
                    </button>
                  </>
                )}
              </>
            ),
        },
        { header: 'K/D/A', render: (row) => `${row.kills}/${row.deaths}/${row.assists}` },
        { header: 'Net worth', render: (row) => row.net_worth.toLocaleString() },
        {
          header: 'Account',
          render: (row) => (
            <a
              href={`https://statlocker.gg/profile/${row.account_id}`}
              target="_blank"
              rel="noreferrer"
            >
              {row.account_id}
            </a>
          ),
        },
      ]}
      rows={participants}
      rowKey={(row) => row.account_id}
    />
  )
}

function AssignPlayer({
  players,
  onAssign,
}: {
  players: Player[]
  onAssign: (choice: ParticipantAssign) => void
}) {
  const [playerId, setPlayerId] = useState('')

  return (
    <span className="admin-assign">
      <select
        aria-label="Player"
        value={playerId}
        onChange={(e) => setPlayerId(e.target.value)}
      >
        <option value="">Unknown</option>
        {players.map((player) => (
          <option key={player.id} value={player.id}>
            {player.name}
          </option>
        ))}
      </select>
      {playerId !== '' && (
        <>
          <button
            type="button"
            onClick={() => onAssign({ player_id: Number(playerId), link: true })}
          >
            Link account
          </button>
          <button
            type="button"
            onClick={() => onAssign({ player_id: Number(playerId) })}
          >
            This match only
          </button>
        </>
      )}
    </span>
  )
}
