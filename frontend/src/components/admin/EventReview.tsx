import { Fragment, useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Player } from '../../types'
import { AdminField } from './AdminField'
import { AdminStatusMessage } from './AdminStatusMessage'
import { errorStatus, type AdminStatus } from './status'
import { ParticipantTable } from './ParticipantTable'
import { formatTime, fromInputTime, toInputTime } from './time'
import type { Candidate, CandidateState, EventDetail, ParticipantAssign } from './types'

const DEADFRAG_TEAMS = 'https://www.deadfrag.com/teams'

const STATE_LABELS: Record<CandidateState, string> = {
  ready: 'Ready',
  check: 'Check this',
  needs_linking: 'Needs linking',
  imported: 'Imported',
  removed: 'Removed from the tournament',
  rejected: 'Rejected',
}

/**
 * One event's possible matches. Ready ones start ticked; approving imports the
 * ticked matches and rejects any ready ones that were unticked.
 */
export function EventReview({
  eventId,
  players,
  onChanged,
}: {
  eventId: number
  players: Player[]
  onChanged: () => void
}) {
  const url = `/review/events/${eventId}`
  const event = useListFetch<EventDetail>(url)
  // Only choices that differ from the default tick.
  const [choices, setChoices] = useState<Record<number, boolean>>({})
  const [status, setStatus] = useState<AdminStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [openedAt] = useState(() => Date.now())

  async function act(work: () => Promise<unknown>, done: string) {
    setBusy(true)
    try {
      await work()
      setStatus({ kind: 'ok', text: done })
    } catch (error) {
      setStatus(errorStatus(error))
    }
    await event.reload()
    onChanged()
    setBusy(false)
  }

  if (event.data === null) {
    return <p>{event.error ?? 'Loading…'}</p>
  }
  const detail = event.data
  const isTicked = (row: Candidate) =>
    choices[row.valve_match_id] ?? row.state === 'ready'
  const open = detail.candidates.filter(
    (row) => row.state !== 'imported' && row.state !== 'rejected',
  )
  const approved = open.filter(isTicked)
  const rejected = open.filter((row) => row.state === 'ready' && !isTicked(row))
  const upcoming = new Date(detail.starts_at).getTime() > openedAt

  function approve() {
    void act(async () => {
      await send('POST', `${url}/approve`, {
        match_ids: approved.map((row) => row.valve_match_id),
        reject_ids: rejected.map((row) => row.valve_match_id),
      })
      setChoices({})
    }, `Imported ${approved.length}, rejected ${rejected.length}`)
  }

  return (
    <section className="admin-event">
      <h3>{detail.name}</h3>
      <p className="admin-hint">
        {formatTime(detail.starts_at)} to {formatTime(detail.ends_at)}
        {detail.deadfrag_url !== null && (
          <>
            {' · '}
            <a href={detail.deadfrag_url} target="_blank" rel="noreferrer">
              Bracket on Deadfrag
            </a>
          </>
        )}
      </p>
      {detail.team_names.length > 0 ? (
        <p>Showing matches between {detail.team_names.join(', ')}.</p>
      ) : (
        <p className="admin-hint">
          No participants set, so every match that could fit is shown. List the teams
          under Tournaments to narrow it down.
        </p>
      )}
      <EventSettings
        key={`${detail.starts_at}|${detail.ends_at}|${detail.series_number}`}
        event={detail}
        busy={busy}
        onSave={(patch) => void act(() => send('PATCH', url, patch), 'Saved')}
      />
      {upcoming ? (
        detail.series_number !== null && (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void act(
                () => send('POST', `${url}/skip`),
                'Moved this and later events back a week',
              )
            }
          >
            No event that week
          </button>
        )
      ) : (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void act(() => send('POST', `${url}/search`), 'Search finished')
          }
        >
          {detail.last_synced_at === null ? 'Find matches' : 'Search again'}
        </button>
      )}

      {detail.candidates.length === 0 && !upcoming && (
        <p>
          {detail.last_synced_at === null
            ? 'Not searched yet.'
            : 'No possible matches found. Teams need linked Steam accounts to be found.'}
        </p>
      )}
      {detail.candidates.map((row, index) => (
        <Fragment key={row.valve_match_id}>
          {(index === 0 || detail.candidates[index - 1].series !== row.series) &&
            row.series > 0 && <h4>Series {row.series}</h4>}
          <div className="admin-candidate">
            <CandidateRow
              candidate={row}
              players={players}
              ticked={isTicked(row)}
              onTick={(ticked) =>
                setChoices({ ...choices, [row.valve_match_id]: ticked })
              }
              onReject={() =>
                void act(
                  () =>
                    send('POST', `${url}/approve`, {
                      reject_ids: [row.valve_match_id],
                    }),
                  `Rejected match ${row.valve_match_id}`,
                )
              }
              onRestore={() =>
                void act(
                  () => send('POST', `${url}/candidates/${row.valve_match_id}/restore`),
                  `Restored match ${row.valve_match_id}`,
                )
              }
              onAssign={(accountId, choice) =>
                void act(
                  () =>
                    send(
                      'PUT',
                      `/review/candidates/${row.valve_match_id}/accounts/${accountId}`,
                      choice,
                    ),
                  'Player updated',
                )
              }
            />
          </div>
        </Fragment>
      ))}
      {open.length > 0 && (
        <button
          type="button"
          className="admin-primary"
          disabled={busy || approved.length + rejected.length === 0}
          onClick={approve}
        >
          Import {approved.length}
          {rejected.length > 0 && `, reject ${rejected.length}`}
        </button>
      )}
      <AdminStatusMessage status={status} />
    </section>
  )
}

function CandidateRow({
  candidate,
  players,
  ticked,
  onTick,
  onReject,
  onRestore,
  onAssign,
}: {
  candidate: Candidate
  players: Player[]
  ticked: boolean
  onTick: (ticked: boolean) => void
  onReject: () => void
  onRestore: () => void
  onAssign: (accountId: number, choice: ParticipantAssign) => void
}) {
  const { state, sides } = candidate
  const open = state !== 'imported' && state !== 'rejected'
  const title = sides.map((side) => side.team_name ?? 'Unknown team').join(' vs ')
  const winner = sides.find((side) => side.won)

  return (
    <>
      <div className="admin-candidate__summary">
        <label>
          {open && (
            <input
              type="checkbox"
              checked={ticked}
              onChange={(e) => onTick(e.target.checked)}
            />
          )}{' '}
          <strong>{title}</strong> · {formatTime(candidate.started_at)} ·{' '}
          {Math.round(candidate.duration_s / 60)} min{winner !== undefined && ' · '}
          {winner !== undefined && `${winner.team_name ?? 'Unknown team'} won`}
        </label>
        <span className={`admin-badge admin-badge--${state}`}>{STATE_LABELS[state]}</span>
        {open && (
          <button type="button" onClick={onReject}>
            Reject
          </button>
        )}
        {state === 'rejected' && (
          <button type="button" onClick={onRestore}>
            Restore
          </button>
        )}
      </div>
      {candidate.notes.length > 0 && (
        <ul>
          {candidate.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      <details>
        <summary>Players (match {candidate.valve_match_id})</summary>
        {state === 'imported' ? (
          <p>Edit this match&apos;s players under Matches.</p>
        ) : (
          sides.map((side, index) => (
            <div key={index}>
              <p>
                {side.team_name ?? 'Unknown team'} ({side.known_players} known) ·{' '}
                <a
                  href={side.deadfrag_url ?? DEADFRAG_TEAMS}
                  target="_blank"
                  rel="noreferrer"
                >
                  {side.deadfrag_url === null ? 'Teams on Deadfrag' : 'Deadfrag'}
                </a>
              </p>
              <ParticipantTable
                participants={side.participants}
                players={players}
                onAssign={onAssign}
              />
            </div>
          ))
        )}
      </details>
    </>
  )
}

function EventSettings({
  event,
  busy,
  onSave,
}: {
  event: EventDetail
  busy: boolean
  onSave: (patch: {
    series_number?: number
    starts_at: string
    ends_at: string
    deadfrag_url?: string
  }) => void
}) {
  const [number, setNumber] = useState(String(event.series_number ?? ''))
  const [start, setStart] = useState(toInputTime(event.starts_at))
  const [end, setEnd] = useState(toInputTime(event.ends_at))
  const [link, setLink] = useState(event.deadfrag_url ?? '')

  return (
    <details>
      <summary>Edit event</summary>
      <div className="admin-row">
        {event.series_number !== null && (
          <AdminField
            label="Number"
            type="number"
            value={number}
            onChange={setNumber}
          />
        )}
        <AdminField
          label="Starts (your time)"
          type="datetime-local"
          value={start}
          onChange={setStart}
        />
        <AdminField
          label="Ends (your time)"
          type="datetime-local"
          value={end}
          onChange={setEnd}
        />
        <AdminField label="Deadfrag link" value={link} onChange={setLink} />
        <button
          type="button"
          disabled={
            busy ||
            (event.series_number !== null && number === '') ||
            start === '' ||
            end === ''
          }
          onClick={() =>
            onSave({
              ...(event.series_number !== null && { series_number: Number(number) }),
              starts_at: fromInputTime(start),
              ends_at: fromInputTime(end),
              // Unchanged links keep following the region's schedule.
              ...(link !== (event.deadfrag_url ?? '') && { deadfrag_url: link }),
            })
          }
        >
          Save
        </button>
      </div>
    </details>
  )
}
