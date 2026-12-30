import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type {
  Player,
  Region,
  TeamDetails,
  TeamDetailsRow,
  TeamSummary,
} from '../../types'
import { TeamLogo } from '../TeamLogo'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { InlineEdit } from './InlineEdit'
import { InlineSelect } from './InlineSelect'
import { LogoUpload } from './LogoUpload'
import { matchesRegion, REGION_OPTIONS } from './regions'
import { RegionFilter } from './RegionFilter'
import { useAdminAction } from './useAdminAction'

type TeamRow = TeamSummary & TeamDetails & { roster: Player[]; linked: number }

/**
 * Admin tab for teams: edit names, regions and Deadfrag pages in place, and
 * open a row for its logo and roster.
 */
export function ManageTeamsTab() {
  const teams = useListFetch<TeamSummary[]>('/teams')
  const details = useListFetch<TeamDetailsRow[]>('/teams/details')
  const players = useListFetch<Player[]>('/players')
  const { status, run, dismiss } = useAdminAction()

  const [search, setSearch] = useState('')
  const [region, setRegion] = useState('')
  const [openId, setOpenId] = useState<number | null>(null)
  const [createName, setCreateName] = useState('')

  const allPlayers = players.data ?? []
  const freeAgents = allPlayers
    .filter((player) => player.team_id === null)
    .toSorted((a, b) => a.name.localeCompare(b.name))

  const allRows: TeamRow[] | null =
    teams.data === null || details.data === null || players.data === null
      ? null
      : teams.data.map((team) => {
          const saved = details.data?.find((row) => row.team_id === team.id)
          const roster = allPlayers.filter((player) => player.team_id === team.id)
          return {
            ...team,
            region: saved?.region ?? null,
            deadfrag_url: saved?.deadfrag_url ?? null,
            roster,
            linked: roster.filter((player) => player.account_id !== null).length,
          }
        })

  const saveDetails = (team: TeamRow, changes: Partial<TeamDetails>) =>
    run(async () => {
      await send('PATCH', `/teams/${team.id}/details`, changes)
      await details.reload()
    }, `Saved ${team.name}`)

  const movePlayer = (player: Player, teamId: number | null, done: string) =>
    run(async () => {
      await send('PATCH', `/players/${player.id}`, { team_id: teamId })
      await players.reload()
    }, done)

  const columns: DataTableColumn<TeamRow>[] = [
    {
      header: 'Name',
      value: (team) => team.name,
      searchable: true,
      render: (team) => (
        <span className="admin-logo">
          {/* Kept when empty, so that the names line up. */}
          <span className="admin-logo__image">
            <TeamLogo url={team.logo_url} className="admin-logo__image" />
          </span>
          <InlineEdit
            label={`Name of ${team.name}`}
            value={team.name}
            maxLength={32}
            onCommit={(name) =>
              run(async () => {
                await send('PATCH', `/teams/${team.id}`, { name })
                await teams.reload()
              }, `Saved ${name}`)
            }
          />
        </span>
      ),
    },
    {
      header: 'Region',
      value: (team) => team.region,
      render: (team) => (
        <InlineSelect
          label={`Region of ${team.name}`}
          value={team.region ?? ''}
          options={REGION_OPTIONS}
          nullLabel="Not set"
          onCommit={(value) =>
            saveDetails(team, { region: value === '' ? null : (value as Region) })
          }
        />
      ),
    },
    {
      header: 'Deadfrag page',
      value: (team) => team.deadfrag_url,
      render: (team) => (
        <span className="admin-cell-link">
          <InlineEdit
            label={`Deadfrag page of ${team.name}`}
            value={team.deadfrag_url ?? ''}
            placeholder="Add link"
            allowEmpty
            onCommit={(value) =>
              saveDetails(team, { deadfrag_url: value === '' ? null : value })
            }
          />
          {team.deadfrag_url !== null && (
            <a
              href={team.deadfrag_url}
              target="_blank"
              rel="noreferrer"
              aria-label={`Open ${team.name} on Deadfrag`}
            >
              ↗
            </a>
          )}
        </span>
      ),
    },
    {
      header: 'Players',
      value: (team) => team.roster.length,
      numeric: true,
      render: (team) => team.roster.length,
    },
    {
      header: 'Steam linked',
      value: (team) => team.linked,
      numeric: true,
      render: (team) =>
        team.roster.length === 0 ? (
          '—'
        ) : (
          <span className={team.linked === 0 ? 'admin-warning' : undefined}>
            {team.linked}/{team.roster.length}
          </span>
        ),
    },
    {
      header: '',
      numeric: true,
      render: (team) => (
        <DeleteButton
          name={team.name}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/teams/${team.id}`)
              setOpenId(null)
              await Promise.all([teams.reload(), details.reload(), players.reload()])
            }, `Deleted ${team.name}`)
          }
        >
          Its players are kept without a team, and it leaves its tournaments. If this
          week&apos;s draft hasn&apos;t locked yet, users who picked its players get
          their souls back. A team that has played matches can&apos;t be deleted until
          those matches are. This can&apos;t be undone.
        </DeleteButton>
      ),
    },
  ]

  function create() {
    const name = createName.trim()
    void run(async () => {
      await send('POST', '/teams', { name })
      setCreateName('')
      await teams.reload()
    }, `Created ${name}`)
  }

  return (
    <section>
      <h2>Teams</h2>
      <p className="admin-hint">
        Click a cell to edit it, or open a row for its logo and roster. Night Shift matches are
        found through linked Steam accounts, so each team needs a few.
      </p>

      <CreatePanel
        title="New team"
        disabled={createName.trim() === ''}
        onSubmit={create}
      >
        <AdminField
          label="Name"
          value={createName}
          onChange={setCreateName}
          maxLength={32}
        />
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={allRows?.filter((team) => matchesRegion(team.region, region)) ?? null}
        error={teams.error ?? details.error ?? players.error}
        total={allRows?.length ?? 0}
        rowKey={(team) => team.id}
        noun="teams"
        search={search}
        onSearch={setSearch}
        filters={<RegionFilter value={region} onChange={setRegion} />}
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(team) => (
          <div>
            <h3>Logo</h3>
            <p className="admin-hint">
              PNG, JPEG or WebP, at most 1 MB. Square ones with a see-through background
              look best.
            </p>
            <LogoUpload
              team={team}
              onUpload={(file) =>
                void run(async () => {
                  await send('PUT', `/teams/${team.id}/logo`, file)
                  await teams.reload()
                }, `Saved the logo of ${team.name}`)
              }
              onRemove={() =>
                void run(async () => {
                  await send('DELETE', `/teams/${team.id}/logo`)
                  await teams.reload()
                }, `Removed the logo of ${team.name}`)
              }
            />
            <h3>Roster</h3>
            {team.roster.length === 0 && (
              <p className="admin-hint">No players assigned yet.</p>
            )}
            <ul className="admin-list">
              {team.roster.map((player) => (
                <li key={player.id}>
                  <strong>{player.name}</strong>
                  {player.account_id === null ? (
                    <span className="admin-warning">No Steam account</span>
                  ) : (
                    <span className="admin-muted">{player.account_id}</span>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      void movePlayer(
                        player,
                        null,
                        `Removed ${player.name} from ${team.name}`,
                      )
                    }
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
            <AdminSelect
              label="Add a player without a team"
              value=""
              onChange={(value) => {
                const player = freeAgents.find((p) => p.id === Number(value))
                if (player !== undefined) {
                  void movePlayer(
                    player,
                    team.id,
                    `Added ${player.name} to ${team.name}`,
                  )
                }
              }}
              placeholder={
                freeAgents.length === 0 ? 'No free agents' : 'Choose a player'
              }
              options={freeAgents.map((player) => ({
                value: String(player.id),
                label: player.name,
              }))}
              disabled={freeAgents.length === 0}
            />
          </div>
        )}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}
