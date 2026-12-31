import type { Player, TeamSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { playerOptions, teamOptions } from './playerOptions'
import { accountOf, accountsFor, NEW_PLAYER, type StandInForm } from './standInForm'
import { formatTime, toInputTime } from './time'
import type { TournamentSummary, UnknownAccounts } from './types'

type StandInFieldsProps = {
  form: StandInForm
  onChange: (form: StandInForm) => void
  teams: TeamSummary[]
  players: Player[]
  tournaments: TournamentSummary[]
  unknown: UnknownAccounts[]
  /** For an entry that exists: its team stays the same. */
  fixedTeam?: boolean
}

/** Who is out, who plays instead, and when. */
export function StandInFields({
  form,
  onChange,
  teams,
  players,
  tournaments,
  unknown,
  fixedTeam = false,
}: StandInFieldsProps) {
  const teamId = form.teamId === '' ? null : Number(form.teamId)
  const account = accountOf(form, unknown)
  const options = playerOptions(players, teams, teamId)
  const events = tournaments
    .filter((row) => row.starts_at !== null && row.ends_at !== null)
    .toSorted((a, b) => (b.starts_at ?? '').localeCompare(a.starts_at ?? ''))

  return (
    <>
      {!fixedTeam && (
        <AdminSelect
          label="Team"
          value={form.teamId}
          onChange={(value) => onChange({ ...form, teamId: value })}
          placeholder="Choose a team"
          options={teamOptions(teams)}
        />
      )}
      <AdminSelect
        label="Out"
        value={form.absentId}
        onChange={(value) => onChange({ ...form, absentId: value })}
        nullLabel="Nobody"
        options={options}
      />
      <AdminSelect
        label="Stand-in"
        value={form.playerId}
        onChange={(value) => onChange({ ...form, playerId: value })}
        nullLabel="Nobody or not known"
        options={[{ value: NEW_PLAYER, label: '+ New player…' }, ...options]}
      />
      {form.playerId === NEW_PLAYER && (
        <AdminField
          label="New player's name"
          value={form.newName}
          onChange={(value) => onChange({ ...form, newName: value })}
          maxLength={32}
        />
      )}
      {form.playerId !== '' && (
        <div className="admin-link-account">
          <AdminField
            label="Link Steam account (id3 or profile URL, optional)"
            value={account}
            onChange={(value) =>
              onChange({ ...form, account: value, accountPicked: false })
            }
          />
          {accountsFor(form, unknown).map(({ accountId, matches }) => (
            <span key={accountId}>
              <button
                type="button"
                disabled={account === String(accountId)}
                onClick={() =>
                  onChange({
                    ...form,
                    account: String(accountId),
                    accountPicked: true,
                  })
                }
              >
                Use {accountId}
              </button>{' '}
              <span className="admin-muted">
                unknown, played {matches} {matches === 1 ? 'match' : 'matches'} for them ·{' '}
                <a
                  href={`https://statlocker.gg/profile/${accountId}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  Look up
                </a>
              </span>
            </span>
          ))}
        </div>
      )}
      <AdminSelect
        label="Fill in the dates of"
        value=""
        onChange={(value) => {
          const event = events.find((row) => String(row.id) === value)
          if (event?.starts_at && event.ends_at) {
            onChange({
              ...form,
              startsAt: toInputTime(event.starts_at),
              endsAt: toInputTime(event.ends_at),
            })
          }
        }}
        placeholder="Choose an event"
        options={events.map((row) => ({
          value: String(row.id),
          label: `${row.name}, ${formatTime(row.starts_at ?? '')}`,
        }))}
      />
      <AdminField
        label="From"
        type="datetime-local"
        value={form.startsAt}
        onChange={(value) => onChange({ ...form, startsAt: value })}
      />
      <AdminField
        label="Until (empty: further notice)"
        type="datetime-local"
        value={form.endsAt}
        onChange={(value) => onChange({ ...form, endsAt: value })}
      />
    </>
  )
}
