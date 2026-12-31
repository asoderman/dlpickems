import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import { formatDate } from '../../format'
import type { Player, TeamSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { playerOptions, teamOptions } from './playerOptions'
import { fromInputTime } from './time'
import { useAdminAction } from './useAdminAction'
import type { RosterMove } from './types'

/** Admin view of players changing teams for good, by date. */
export function RosterMoves() {
  const moves = useListFetch<RosterMove[]>('/roster-moves')
  const teams = useListFetch<TeamSummary[]>('/teams')
  const players = useListFetch<Player[]>('/players')
  const { status, run, dismiss } = useAdminAction()

  const [playerId, setPlayerId] = useState('')
  const [teamId, setTeamId] = useState('')
  const [day, setDay] = useState('')
  const [search, setSearch] = useState('')
  const [teamFilter, setTeamFilter] = useState('')

  const options = teamOptions(teams.data ?? [])
  const reload = () => Promise.all([moves.reload(), players.reload()])

  const columns: DataTableColumn<RosterMove>[] = [
    {
      header: 'Player',
      value: (move) => move.player.name,
      searchable: true,
      render: (move) => move.player.name,
    },
    {
      header: 'From',
      value: (move) => move.from_team?.name ?? null,
      searchable: true,
      render: (move) =>
        move.from_team?.name ?? (move.from_deleted_team ? 'Deleted team' : 'No team'),
    },
    {
      header: 'To',
      value: (move) => move.to_team?.name ?? null,
      searchable: true,
      render: (move) => move.to_team?.name ?? 'No team',
    },
    {
      header: 'Date',
      value: (move) => Date.parse(move.effective_at),
      render: (move) => formatDate(move.effective_at),
    },
    {
      header: '',
      numeric: true,
      render: (move) =>
        move.can_undo && (
          <DeleteButton
            name={`the move of ${move.player.name}`}
            label="Undo"
            onDelete={() =>
              run(async () => {
                await send('DELETE', `/roster-moves/${move.id}`)
                await reload()
              }, `Undid the move of ${move.player.name}`)
            }
          >
            Puts them back on {move.from_team?.name ?? 'no team'}, as if they had never
            moved. If that team isn&apos;t playing this week, users who drafted them get
            their souls back until teams lock.
          </DeleteButton>
        ),
    },
  ]

  function create() {
    const player = players.data?.find((row) => String(row.id) === playerId)
    void run(async () => {
      await send('PATCH', `/players/${playerId}`, {
        team_id: teamId === '' ? null : Number(teamId),
        team_since: fromInputTime(`${day}T00:00`),
      })
      setPlayerId('')
      await reload()
    }, `Moved ${player?.name}`)
  }

  return (
    <section>
      <h2>Roster moves</h2>
      <p className="admin-hint">
        For players who changed teams for good. Matches before the date keep the old
        team. If the new team isn&apos;t playing this week, users who drafted them get
        their souls back until teams lock.
      </p>

      <CreatePanel
        title="New move"
        submitLabel="Save"
        disabled={playerId === '' || day === ''}
        onSubmit={create}
      >
        <AdminSelect
          label="Player"
          value={playerId}
          onChange={setPlayerId}
          placeholder="Choose a player"
          options={playerOptions(players.data ?? [], teams.data ?? [])}
        />
        <AdminSelect
          label="New team"
          value={teamId}
          onChange={setTeamId}
          nullLabel="No team"
          options={options}
        />
        <AdminField
          label="Since (today or earlier)"
          type="date"
          value={day}
          onChange={setDay}
        />
        <p className="admin-hint">
          This replaces the player&apos;s moves from that day on, if there are any.
        </p>
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={
          moves.data?.filter(
            (move) =>
              teamFilter === '' ||
              String(move.from_team?.id) === teamFilter ||
              String(move.to_team?.id) === teamFilter,
          ) ?? null
        }
        error={moves.error ?? teams.error ?? players.error}
        total={moves.data?.length ?? 0}
        rowKey={(move) => move.id}
        noun="moves"
        search={search}
        onSearch={setSearch}
        filters={
          <select
            aria-label="Filter by team"
            value={teamFilter}
            onChange={(event) => setTeamFilter(event.target.value)}
          >
            <option value="">All teams</option>
            {options.map((team) => (
              <option key={team.value} value={team.value}>
                {team.label}
              </option>
            ))}
          </select>
        }
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}
