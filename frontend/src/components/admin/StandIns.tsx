import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Player, StandIn, TeamSummary } from '../../types'
import { AdminTable } from './AdminTable'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { StandInFields } from './StandInFields'
import {
  EMPTY_FORM,
  formOf,
  isComplete,
  lacksAccount,
  NEW_PLAYER,
  toChanges,
  toPayload,
  type StandInForm,
} from './standInForm'
import { formatTime, toInputTime } from './time'
import { useAdminAction } from './useAdminAction'
import type { Absence, TournamentSummary, UnknownAccounts } from './types'

const STATUS = { upcoming: 'Upcoming', current: 'Current', past: 'Past' }

function describe(entry: StandIn): string {
  if (entry.absent === null) {
    return `${entry.player?.name} for ${entry.team.name}`
  }
  return entry.player === null
    ? `${entry.absent.name} being out`
    : `${entry.player.name} for ${entry.absent.name}`
}

/** Admin view of who is out for a while, and who plays instead. */
export function StandIns() {
  const entries = useListFetch<StandIn[]>('/stand-ins')
  const absences = useListFetch<Absence[]>('/stand-ins/unrecorded')
  const unknown = useListFetch<UnknownAccounts[]>('/stand-ins/unknown-accounts')
  const teams = useListFetch<TeamSummary[]>('/teams')
  const players = useListFetch<Player[]>('/players')
  const tournaments = useListFetch<TournamentSummary[]>('/tournaments')
  const { status, run, dismiss } = useAdminAction()

  const [form, setForm] = useState<StandInForm>(EMPTY_FORM)
  const [search, setSearch] = useState('')
  const [shown, setShown] = useState('') // '' = all
  const [openId, setOpenId] = useState<number | null>(null)
  const panel = useRef<HTMLDetailsElement>(null)

  const choices = {
    teams: teams.data ?? [],
    players: players.data ?? [],
    tournaments: tournaments.data ?? [],
    unknown: unknown.data ?? [],
  }
  const reload = () =>
    Promise.all([
      entries.reload(),
      absences.reload(),
      unknown.reload(),
      players.reload(),
    ])

  function create() {
    void run(async () => {
      await send('POST', '/stand-ins', {
        team_id: Number(form.teamId),
        ...toPayload(form, choices.unknown),
      })
      setForm(EMPTY_FORM)
      await reload()
    }, 'Saved the stand-in')
  }

  function record(absence: Absence, playerId: number) {
    const [account] = absence.unknown
    const isNew = absence.extra.length === 0 && absence.unknown.length === 1
    setForm({
      ...EMPTY_FORM,
      teamId: String(absence.team.id),
      absentId: String(playerId),
      // With several, it isn't clear who replaced whom.
      playerId:
        absence.extra.length === 1
          ? String(absence.extra[0].id)
          : isNew
            ? NEW_PLAYER
            : '',
      account: isNew ? String(account.account_id) : '',
      accountPicked: isNew,
      startsAt: toInputTime(absence.starts_at),
      endsAt: toInputTime(absence.ends_at),
    })
    if (panel.current !== null) {
      panel.current.open = true
      panel.current.scrollIntoView({ block: 'center' })
    }
  }

  const columns: DataTableColumn<StandIn>[] = [
    {
      header: 'Team',
      value: (entry) => entry.team.name,
      searchable: true,
      render: (entry) => entry.team.name,
    },
    {
      header: 'Out',
      value: (entry) => entry.absent?.name ?? null,
      searchable: true,
      render: (entry) => entry.absent?.name ?? '—',
    },
    {
      header: 'Stand-in',
      value: (entry) => entry.player?.name ?? null,
      searchable: true,
      render: (entry) =>
        entry.player === null ? (
          <span className="admin-warning">Nobody</span>
        ) : lacksAccount(entry, choices.unknown) ? (
          <span className="admin-actions">
            {entry.player.name}
            <button
              type="button"
              aria-label={`Link an account to ${entry.player.name}`}
              onClick={() => setOpenId(entry.id)}
            >
              No stats: link account
            </button>
          </span>
        ) : (
          entry.player.name
        ),
    },
    {
      header: 'From',
      value: (entry) => Date.parse(entry.starts_at),
      render: (entry) => formatTime(entry.starts_at),
    },
    {
      header: 'Until',
      value: (entry) => (entry.ends_at === null ? null : Date.parse(entry.ends_at)),
      render: (entry) =>
        entry.ends_at === null ? 'Further notice' : formatTime(entry.ends_at),
    },
    {
      header: 'Status',
      value: (entry) => STATUS[entry.status],
      render: (entry) => STATUS[entry.status],
    },
    {
      header: '',
      numeric: true,
      render: (entry) => (
        <span className="admin-actions">
          {entry.status === 'current' && (
            <button
              type="button"
              onClick={() =>
                void run(async () => {
                  await send('PATCH', `/stand-ins/${entry.id}`, {
                    ends_at: new Date().toISOString(),
                  })
                  await reload()
                }, `Ended ${describe(entry)}`)
              }
            >
              End now
            </button>
          )}
          <DeleteButton
            name={describe(entry)}
            onDelete={() =>
              run(async () => {
                await send('DELETE', `/stand-ins/${entry.id}`)
                setOpenId(null)
                await reload()
              }, `Deleted ${describe(entry)}`)
            }
          >
            Use this for mistakes; if the player is back, end it instead. Until teams
            lock, users who drafted the stand-in get their souls back if that player no
            longer plays.
          </DeleteButton>
        </span>
      ),
    },
  ]

  const missed = (absences.data ?? []).flatMap((absence) =>
    absence.missing.map((player) => ({ absence, player })),
  )

  return (
    <section>
      <h2>Stand-ins</h2>
      <p className="admin-hint">
        For players who are out for a while. Users who drafted one keep them and get the
        stand-in&apos;s points for the matches they missed. Score a week again if it was
        scored before. For someone who left for good, use Roster moves.
      </p>

      <CreatePanel
        ref={panel}
        title="New stand-in"
        submitLabel="Save"
        disabled={!isComplete(form)}
        onSubmit={create}
      >
        <StandInFields form={form} onChange={setForm} {...choices} />
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={
          entries.data?.filter(
            (entry) => shown === '' || (entry.status === 'past') === (shown === 'past'),
          ) ?? null
        }
        error={entries.error ?? unknown.error ?? teams.error ?? players.error ?? tournaments.error}
        total={entries.data?.length ?? 0}
        rowKey={(entry) => entry.id}
        noun="stand-ins"
        search={search}
        onSearch={setSearch}
        filters={
          <select
            aria-label="Filter by status"
            value={shown}
            onChange={(event) => setShown(event.target.value)}
          >
            <option value="">All</option>
            <option value="active">Current and upcoming</option>
            <option value="past">Past</option>
          </select>
        }
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(entry) => (
          <EditStandIn
            // Starts over with what was saved.
            key={JSON.stringify(entry)}
            entry={entry}
            choices={choices}
            onSave={(changes) =>
              run(async () => {
                await send('PATCH', `/stand-ins/${entry.id}`, changes)
                await reload()
              }, 'Saved the stand-in')
            }
          />
        )}
      />

      <div className="admin-card">
        <h3>Missed events</h3>
        <p className="admin-hint">
          Players whose team played an event without them, from imported matches. An
          unknown account may be their stand-in: Record adds a new player with it, or
          links it to one you choose. If it is their own second account, link it to them
          under Players instead.
        </p>
        {absences.error !== null && <p className="error">{absences.error}</p>}
        {absences.data !== null && missed.length === 0 && <p>Nobody is unaccounted for.</p>}
        {missed.length > 0 && (
          <AdminTable
            columns={[
              { header: 'Event', render: ({ absence }) => absence.tournament_name },
              { header: 'Team', render: ({ absence }) => absence.team.name },
              { header: 'Missing', render: ({ player }) => player.name },
              {
                header: 'Played instead',
                render: ({ absence }) => <PlayedInstead absence={absence} />,
              },
              {
                header: '',
                render: ({ absence, player }) => (
                  <button
                    type="button"
                    aria-label={`Record ${player.name} missing ${absence.tournament_name}`}
                    onClick={() => record(absence, player.id)}
                  >
                    Record
                  </button>
                ),
              },
            ]}
            rows={missed}
            rowKey={({ absence, player }) =>
              `${absence.tournament_id}-${absence.team.id}-${player.id}`
            }
          />
        )}
      </div>
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}

function PlayedInstead({ absence }: { absence: Absence }) {
  if (absence.extra.length === 0 && absence.unknown.length === 0) {
    return '—'
  }
  return (
    <>
      {absence.extra.map((player) => (
        <div key={player.id}>{player.name}</div>
      ))}
      {absence.unknown.map(({ account_id, match_ids }) => (
        <div key={account_id}>
          <Link to={`?tab=matches&match=${match_ids[0]}`}>
            Unknown account {account_id}
          </Link>{' '}
          <span className="admin-muted">
            ({match_ids.length} {match_ids.length === 1 ? 'match' : 'matches'})
          </span>
        </div>
      ))}
    </>
  )
}

function EditStandIn({
  entry,
  choices,
  onSave,
}: {
  entry: StandIn
  choices: {
    teams: TeamSummary[]
    players: Player[]
    tournaments: TournamentSummary[]
    unknown: UnknownAccounts[]
  }
  onSave: (changes: ReturnType<typeof toChanges>) => Promise<boolean>
}) {
  const [form, setForm] = useState(() => formOf(entry))
  return (
    <form
      className="admin-row"
      onSubmit={(event) => {
        event.preventDefault()
        void onSave(toChanges(form, entry, choices.unknown)).then(
          // Linked now. A new player shows up as a changed entry.
          (saved) => saved && setForm((current) => ({ ...current, account: '' })),
        )
      }}
    >
      <StandInFields form={form} onChange={setForm} fixedTeam {...choices} />
      <button type="submit" className="admin-primary" disabled={!isComplete(form)}>
        Save
      </button>
    </form>
  )
}
