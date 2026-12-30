import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Player, TeamSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { InlineEdit } from './InlineEdit'
import { InlineSelect } from './InlineSelect'
import { PlayerAccountList } from './PlayerAccountList'
import { steamAccountFields } from './steamAccount'
import { fromInputTime } from './time'
import { useAdminAction, type RunAction } from './useAdminAction'
import type { PlayerPatch } from './types'

const NO_TEAM = 'none'

/** Admin tab for players: edit names, teams and Steam accounts in place. */
export function ManagePlayersTab() {
  const players = useListFetch<Player[]>('/players')
  const teams = useListFetch<TeamSummary[]>('/teams')
  const { status, run, dismiss } = useAdminAction()

  const [search, setSearch] = useState('')
  const [teamFilter, setTeamFilter] = useState('') // '' = all, NO_TEAM = no team
  const [unlinkedOnly, setUnlinkedOnly] = useState(false)
  const [openId, setOpenId] = useState<number | null>(null)

  const [createName, setCreateName] = useState('')
  const [createTeamId, setCreateTeamId] = useState('')
  const [createAccount, setCreateAccount] = useState('')

  const teamNames = new Map((teams.data ?? []).map((team) => [team.id, team.name]))
  const teamOptions = (teams.data ?? [])
    .map((team) => ({ value: String(team.id), label: team.name }))
    .toSorted((a, b) => a.label.localeCompare(b.label))

  const rows = players.data?.filter(
    (player) =>
      (teamFilter === '' || String(player.team_id ?? NO_TEAM) === teamFilter) &&
      (!unlinkedOnly || player.account_id === null),
  )

  const patch = (player: Player, changes: PlayerPatch) =>
    run(async () => {
      await send('PATCH', `/players/${player.id}`, changes)
      await players.reload()
    }, `Saved ${changes.name ?? player.name}`)

  const columns: DataTableColumn<Player>[] = [
    {
      header: 'Name',
      value: (player) => player.name,
      searchable: true,
      render: (player) => (
        <InlineEdit
          label={`Name of ${player.name}`}
          value={player.name}
          maxLength={32}
          onCommit={(name) => patch(player, { name })}
        />
      ),
    },
    {
      header: 'Team',
      hint: "If a player's new team isn't playing this week, users who drafted them get their souls back. That only happens until teams lock, and changing the team back doesn't undo it.",
      value: (player) =>
        player.team_id === null ? null : (teamNames.get(player.team_id) ?? null),
      searchable: true,
      render: (player) => (
        <InlineSelect
          label={`Team of ${player.name}`}
          value={String(player.team_id ?? '')}
          options={teamOptions}
          nullLabel="No team"
          onCommit={(value) =>
            patch(player, { team_id: value === '' ? null : Number(value) })
          }
        />
      ),
    },
    {
      header: 'Main Steam account',
      value: (player) => player.account_id,
      searchable: true,
      render: (player) => (
        <InlineEdit
          label={`Main Steam account of ${player.name}`}
          value={String(player.account_id ?? '')}
          placeholder="Add id or profile URL"
          onCommit={(value) =>
            patch(player, steamAccountFields(value))
          }
        />
      ),
    },
    {
      header: '',
      numeric: true,
      render: (player) => (
        <DeleteButton
          name={player.name}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/players/${player.id}`)
              setOpenId(null)
              await players.reload()
            }, `Deleted ${player.name}`)
          }
        >
          This also deletes their match stats, linked Steam accounts and team history,
          and removes them from every user team. Users get their souls back if this
          week&apos;s draft hasn&apos;t locked yet. This can&apos;t be undone.
        </DeleteButton>
      ),
    },
  ]

  function create() {
    void run(async () => {
      await send('POST', '/players', {
        name: createName.trim(),
        team_id: createTeamId === '' ? null : Number(createTeamId),
        ...(createAccount.trim() !== '' && steamAccountFields(createAccount)),
      })
      setCreateName('')
      setCreateAccount('')
      await players.reload()
    }, `Created ${createName.trim()}`)
  }

  return (
    <section>
      <h2>Players</h2>
      <p className="admin-hint">
        Click a cell to edit it. A new team counts from now on; to correct one for
        matches already played, open the row and set the date they joined.
      </p>

      <CreatePanel
        title="New player"
        disabled={createName.trim() === ''}
        onSubmit={create}
      >
        <AdminField
          label="Name"
          value={createName}
          onChange={setCreateName}
          maxLength={32}
        />
        <AdminSelect
          label="Team"
          value={createTeamId}
          onChange={setCreateTeamId}
          nullLabel="No team"
          options={teamOptions}
        />
        <AdminField
          label="Steam account (id3 or profile URL)"
          value={createAccount}
          onChange={setCreateAccount}
        />
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={rows ?? null}
        error={players.error ?? teams.error}
        total={players.data?.length ?? 0}
        rowKey={(player) => player.id}
        noun="players"
        search={search}
        onSearch={setSearch}
        filters={
          <>
            <select
              aria-label="Filter by team"
              value={teamFilter}
              onChange={(event) => setTeamFilter(event.target.value)}
            >
              <option value="">All teams</option>
              <option value={NO_TEAM}>No team</option>
              {teamOptions.map((team) => (
                <option key={team.value} value={team.value}>
                  {team.label}
                </option>
              ))}
            </select>
            <label className="admin-check">
              <input
                type="checkbox"
                checked={unlinkedOnly}
                onChange={(event) => setUnlinkedOnly(event.target.checked)}
              />
              No Steam account
            </label>
          </>
        }
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(player) => (
          <div className="admin-columns">
            <TeamSince
              player={player}
              teamName={
                player.team_id === null
                  ? 'no team'
                  : (teamNames.get(player.team_id) ?? 'this team')
              }
              onSave={(team_since) => patch(player, { team_since })}
            />
            <PlayerAccountList
              // Reloads when the main account is edited in the table.
              key={player.account_id}
              player={player}
              run={run}
              onChanged={players.reload}
            />
          </div>
        )}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}

/** Correct when a player joined their current team, for matches already played. */
function TeamSince({
  player,
  teamName,
  onSave,
}: {
  player: Player
  teamName: string
  onSave: (since: string) => ReturnType<RunAction>
}) {
  const [day, setDay] = useState('')

  async function save() {
    if (await onSave(fromInputTime(`${day}T00:00`))) {
      setDay('')
    }
  }

  return (
    <div>
      <h3>Team date</h3>
      <p className="admin-hint">
        Counts {player.name} as on {teamName} from this day, replacing any team changes
        saved since then.
      </p>
      <div className="admin-row">
        <AdminField label="Since" type="date" value={day} onChange={setDay} />
        <button type="button" disabled={day === ''} onClick={() => void save()}>
          Save date
        </button>
      </div>
    </div>
  )
}
