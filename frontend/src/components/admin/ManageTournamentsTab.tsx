import { useRef, useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type {
  MatchSummary,
  Player,
  Region,
  TeamDetailsRow,
  TeamSummary,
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
import { formatTime, fromInputTime, toInputTime } from './time'
import { TournamentTeams } from './TournamentTeams'
import { useAdminAction } from './useAdminAction'
import type { Tournament, TournamentPatch, TournamentSummary } from './types'

/** Scroll to the table row that a panel opened under. */
function scrollToRow(panel: HTMLElement | null) {
  panel?.closest('tr')?.previousElementSibling?.scrollIntoView({ block: 'start' })
}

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
  const [createdId, setCreatedId] = useState<number | null>(null)

  const [createName, setCreateName] = useState('')
  const [createRegion, setCreateRegion] = useState('')
  const [createStart, setCreateStart] = useState('')
  const createPanel = useRef<HTMLDetailsElement>(null)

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

  /** Fill in the form for the week before a tournament, to check and create. */
  function prefillWeekBefore(tournament: TournamentSummary) {
    const previous = tournament.missing_before
    const panel = createPanel.current
    if (previous === null || panel === null) return
    setCreateName(previous.name)
    setCreateRegion(tournament.region ?? '')
    setCreateStart(toInputTime(previous.starts_at))
    panel.open = true
    panel.scrollIntoView({ block: 'nearest' })
    // Enter then creates it.
    panel.querySelector('input')?.focus({ preventScroll: true })
  }

  /** Per region, the tournament after its latest missing week. */
  const templates = REGION_OPTIONS.map(({ value, label }) => {
    const [after] = (tournaments.data ?? [])
      .filter((row) => row.region === value && row.missing_before !== null)
      .toSorted((a, b) => (b.starts_at ?? '').localeCompare(a.starts_at ?? ''))
    return { region: value, label, after }
  })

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
          This also deletes its Night Shift event, if it has one. Its matches are kept without a tournament. Users who drafted a random qualifying player from it who isn&apos;t known yet lose them and get their souls back. This can&apos;t be undone.
        </DeleteButton>
      ),
    },
  ]

  function create() {
    const name = createName.trim()
    void run(async () => {
      const created = await send<Tournament>('POST', '/tournaments', {
        name,
        region: createRegion === '' ? null : createRegion,
        starts_at: createStart === '' ? null : fromInputTime(createStart),
      })
      setCreateName('')
      setCreateRegion('')
      setCreateStart('')
      await tournaments.reload()
      // Its teams come next, so show it even if a filter would hide it.
      setSearch('')
      if (!matchesRegion(created.region, region)) setRegion('')
      setCreatedId(created.id)
      setOpenId(created.id)
    }, `Created ${name}`)
  }

  return (
    <section>
      <h2>Tournaments</h2>
      <p className="admin-hint">
        Click a cell to edit it. To fill in a past week, pick its region under
        &quot;New tournament&quot;, add the teams that played, then find their matches.
      </p>
      <CreatePanel
        ref={createPanel}
        title="New tournament"
        disabled={createName.trim() === ''}
        onSubmit={create}
      >
        <div className="admin-templates" role="group" aria-label="Fill in a past week">
          <span className="admin-muted">Fill in a past week</span>
          {templates.map(({ region: value, label, after }) => {
            const previous = after?.missing_before ?? null
            return (
              <button
                key={value}
                type="button"
                disabled={previous === null}
                title={
                  previous === null
                    ? `No ${label} Night Shift is missing the week before it`
                    : previous.name
                }
                onClick={() => after !== undefined && prefillWeekBefore(after)}
              >
                {label}
                {previous !== null && ` #${previous.number}`}
              </button>
            )
          })}
        </div>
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
          <div ref={tournament.id === createdId ? scrollToRow : undefined}>
            {tournament.missing_before !== null && (
              <div className="admin-row">
                <button type="button" onClick={() => prefillWeekBefore(tournament)}>
                  Add the week before (#{tournament.missing_before.number})
                </button>
              </div>
            )}
            <TournamentTeams
              tournament={tournament}
              teams={teams.data ?? []}
              details={teamDetails.data ?? []}
              players={players.data ?? []}
              onChange={(changes, done) => patch(tournament, changes, done)}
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
