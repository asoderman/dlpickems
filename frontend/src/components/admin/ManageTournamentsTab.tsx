import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type {
  MatchSummary,
  Player,
  Region,
  TeamDetailsRow,
  TeamSummary,
  TournamentPatch,
  TournamentSummary,
} from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminTable } from './AdminTable'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { EventReview } from './EventReview'
import { InlineEdit } from './InlineEdit'
import { InlineSelect } from './InlineSelect'
import { matchSummaryColumns } from './MatchSummaryColumns'
import { RegionFilter } from './RegionFilter'
import { matchesRegion, REGION_OPTIONS } from './regions'
import { send } from './request'
import { formatTime, fromInputTime, toInputTime } from './time'
import { TournamentTeams } from './TournamentTeams'
import { useAdminAction } from './useAdminAction'

/**
 * Admin tab for tournaments: edit names, regions and start times in place, and
 * open a row for its teams and matches, including finding missing ones.
 */
export function ManageTournamentsTab() {
  const tournaments = useListFetch<TournamentSummary[]>('/tournaments')
  const matches = useListFetch<MatchSummary[]>('/matches')
  const teams = useListFetch<TeamSummary[]>('/teams')
  const teamDetails = useListFetch<TeamDetailsRow[]>('/teams/details')
  const players = useListFetch<Player[]>('/players')
  const { status, run, dismiss } = useAdminAction()

  const [search, setSearch] = useState('')
  const [region, setRegion] = useState('')
  const [openId, setOpenId] = useState<number | null>(null)
  const [rescoring, setRescoring] = useState(false)

  const [createName, setCreateName] = useState('')
  const [createRegion, setCreateRegion] = useState('')
  const [createStart, setCreateStart] = useState('')

  const teamNames = new Map((teams.data ?? []).map((team) => [team.id, team.name]))
  const teamsOf = (tournament: TournamentSummary) =>
    tournament.team_ids
      .map((id) => teamNames.get(id) ?? '…')
      .toSorted()
      .join(', ')

  const allMatches = matches.data ?? []
  const freeMatches = allMatches.filter((match) => match.tournament_id === null)
  const matchesOf = (tournament: TournamentSummary) =>
    allMatches.filter((match) => match.tournament_id === tournament.id)

  const reload = () => Promise.all([tournaments.reload(), matches.reload()])

  const patch = (
    tournament: TournamentSummary,
    changes: TournamentPatch,
    done = `Saved ${changes.name ?? tournament.name}`,
  ) =>
    run(async () => {
      await send('PATCH', `/tournaments/${tournament.id}`, changes)
      await tournaments.reload()
    }, done)

  async function rescore(tournament: TournamentSummary) {
    setRescoring(true)
    await run(async () => {
      try {
        for (const scheme_id of tournament.outdated_schemes) {
          await send('POST', `/scores/tournament/${tournament.id}`, { scheme_id })
        }
      } finally {
        await tournaments.reload()
      }
    }, `Rescored ${tournament.name}`)
    setRescoring(false)
  }

  const columns: DataTableColumn<TournamentSummary>[] = [
    {
      header: 'Name',
      value: (tournament) => tournament.name,
      searchable: true,
      render: (tournament) => (
        <InlineEdit
          label={`Name of ${tournament.name}`}
          value={tournament.name}
          maxLength={128}
          onCommit={(name) => patch(tournament, { name })}
        />
      ),
    },
    {
      header: 'Region',
      value: (tournament) => tournament.region,
      render: (tournament) => (
        <InlineSelect
          label={`Region of ${tournament.name}`}
          value={tournament.region ?? ''}
          options={REGION_OPTIONS}
          nullLabel="Not set"
          onCommit={(value) =>
            patch(tournament, { region: value === '' ? null : (value as Region) })
          }
        />
      ),
    },
    {
      header: 'Starts (your time)',
      value: (tournament) =>
        tournament.starts_at === null ? null : new Date(tournament.starts_at).getTime(),
      render: (tournament) => (
        <InlineEdit
          label={`Start of ${tournament.name}`}
          value={tournament.starts_at === null ? '' : toInputTime(tournament.starts_at)}
          type="datetime-local"
          format={(value) => formatTime(fromInputTime(value))}
          placeholder="Set start"
          onCommit={(value) => patch(tournament, { starts_at: fromInputTime(value) })}
        />
      ),
    },
    {
      header: 'Teams',
      value: (tournament) => teamsOf(tournament) || null,
      searchable: true,
      render: (tournament) =>
        teamsOf(tournament) || (
          <button type="button" onClick={() => setOpenId(tournament.id)}>
            Add teams
          </button>
        ),
    },
    {
      header: 'Matches',
      value: (tournament) => matchesOf(tournament).length,
      numeric: true,
      render: (tournament) =>
        matches.data === null ? '…' : matchesOf(tournament).length,
    },
    {
      header: 'Scores',
      value: (tournament) => tournament.outdated_schemes.length,
      render: (tournament) =>
        tournament.outdated_schemes.length === 0 ? (
          <span className="admin-muted">—</span>
        ) : (
          <span className="admin-actions">
            <span className="admin-warning">Outdated</span>
            <button
              type="button"
              disabled={rescoring}
              onClick={() => void rescore(tournament)}
            >
              Rescore
            </button>
          </span>
        ),
    },
    {
      header: '',
      numeric: true,
      render: (tournament) => (
        <DeleteButton
          name={tournament.name}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/tournaments/${tournament.id}`)
              setOpenId(null)
              await reload()
            }, `Deleted ${tournament.name}`)
          }
        >
          This also deletes its saved scores and its Night Shift event, if it has
          one. Its matches are kept without a tournament. This can&apos;t be undone.
        </DeleteButton>
      ),
    },
  ]

  function create() {
    const name = createName.trim()
    void run(async () => {
      await send('POST', '/tournaments', {
        name,
        region: createRegion === '' ? null : createRegion,
        starts_at: createStart === '' ? null : fromInputTime(createStart),
      })
      setCreateName('')
      setCreateRegion('')
      setCreateStart('')
      await tournaments.reload()
    }, `Created ${name}`)
  }

  return (
    <section>
      <h2>Tournaments</h2>
      <p className="admin-hint">
        Click a cell to edit it. To fill in a past tournament, set its start time, open
        the row, add the teams that played, then find their matches.
      </p>
      {tournaments.data?.some((t) => t.outdated_schemes.length > 0) && (
        <p className="admin-notice">
          Match stats changed since some tournaments were scored. Rescoring replaces
          their saved scores, using every user team&apos;s current players and items.
        </p>
      )}

      <CreatePanel
        title="New tournament"
        disabled={createName.trim() === ''}
        onSubmit={create}
      >
        <AdminField
          label="Name"
          value={createName}
          onChange={setCreateName}
          maxLength={128}
        />
        <AdminSelect
          label="Region"
          value={createRegion}
          onChange={setCreateRegion}
          nullLabel="Not set"
          options={REGION_OPTIONS}
        />
        <AdminField
          label="Starts (your time)"
          type="datetime-local"
          value={createStart}
          onChange={setCreateStart}
        />
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={
          tournaments.data?.filter((row) => matchesRegion(row.region, region)) ?? null
        }
        error={
          tournaments.error ??
          matches.error ??
          teams.error ??
          teamDetails.error ??
          players.error
        }
        total={tournaments.data?.length ?? 0}
        rowKey={(tournament) => tournament.id}
        noun="tournaments"
        search={search}
        onSearch={setSearch}
        filters={<RegionFilter value={region} onChange={setRegion} />}
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(tournament) => (
          <div>
            <TournamentTeams
              tournament={tournament}
              teams={teams.data ?? []}
              details={teamDetails.data ?? []}
              players={players.data ?? []}
              onChange={(changes, done) => void patch(tournament, changes, done)}
            />
            <h3>Matches</h3>
            {matchesOf(tournament).length === 0 ? (
              <p className="admin-hint">No matches assigned yet.</p>
            ) : (
              <AdminTable
                columns={[
                  ...matchSummaryColumns,
                  {
                    header: '',
                    render: (match) => (
                      <button
                        type="button"
                        onClick={() =>
                          void run(async () => {
                            await send(
                              'DELETE',
                              `/tournaments/${tournament.id}/matches/${match.id}`,
                            )
                            await reload()
                          }, `Removed match from ${tournament.name}`)
                        }
                      >
                        Remove
                      </button>
                    ),
                  },
                ]}
                rows={matchesOf(tournament)}
                rowKey={(match) => match.id}
              />
            )}
            <AdminSelect
              label="Add a match without a tournament"
              value=""
              onChange={(value) =>
                void run(async () => {
                  await send('POST', `/tournaments/${tournament.id}/matches`, {
                    match_id: Number(value),
                  })
                  await reload()
                }, `Added match to ${tournament.name}`)
              }
              placeholder={
                freeMatches.length === 0 ? 'No unassigned matches' : 'Choose a match'
              }
              options={freeMatches.map((match) => ({
                value: String(match.id),
                label: `${new Date(match.date_played).toLocaleDateString()} ${
                  match.team1_name
                } vs ${match.team2_name}`,
              }))}
              disabled={freeMatches.length === 0}
            />
            {tournament.event_id === null ? (
              <>
                <h3>Find matches</h3>
                <p className="admin-hint">
                  Set a region and start time to search for this tournament&apos;s
                  matches.
                </p>
              </>
            ) : (
              <EventReview
                // Reloads when the time or teams change.
                key={`${tournament.starts_at}|${tournament.ends_at}|${tournament.team_ids.join()}`}
                eventId={tournament.event_id}
                players={players.data ?? []}
                onChanged={() => void Promise.all([reload(), players.reload()])}
              />
            )}
          </div>
        )}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}
