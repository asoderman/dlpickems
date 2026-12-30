import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Player } from '../../types'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import { errorStatus, type AdminStatus } from './status'
import { EventReview } from './EventReview'
import { ScheduleSettings } from './ScheduleSettings'
import { SuggestionList } from './SuggestionList'
import { SyncStep } from './SyncStep'
import { formatTime } from './time'
import type { EventSchedule, EventSummary, Suggestion, SyncStatus } from './types'

/**
 * Admin tab for everything the sync found: Night Shift matches to import,
 * Steam accounts to link and roster changes. Nothing applies until approved.
 */
export function ReviewTab() {
  const sync = useListFetch<SyncStatus>('/review/sync')
  const events = useListFetch<EventSummary[]>('/review/events')
  const suggestions = useListFetch<Suggestion[]>('/review/suggestions')
  const players = useListFetch<Player[]>('/players')
  const schedules = useListFetch<EventSchedule[]>('/review/schedules')

  const [pickedId, setPickedId] = useState('')
  const [status, setStatus] = useState<AdminStatus | null>(null)
  // Remounts the open event so it reloads after changes made elsewhere.
  const [version, setVersion] = useState(0)

  const allEvents = events.data ?? []
  // Newest first, so the first one that has started is the latest.
  const latest = allEvents.find((event) => new Date(event.starts_at) <= new Date())
  const selectedId = pickedId || String((latest ?? allEvents.at(-1))?.id ?? '')

  const reloadLists = () =>
    Promise.all([
      sync.reload(),
      events.reload(),
      suggestions.reload(),
      players.reload(),
      schedules.reload(),
    ])

  async function reloadAll() {
    await reloadLists()
    setVersion((value) => value + 1)
  }

  async function resolve(work: Promise<unknown>, done: string) {
    try {
      await work
      setStatus({ kind: 'ok', text: done })
    } catch (error) {
      setStatus(errorStatus(error))
    }
    await reloadAll()
  }

  const lastSearch: AdminStatus | null =
    sync.data === null || sync.data.started_at === null
      ? null
      : {
          kind: sync.data.ok ? 'ok' : 'error',
          text: `Last search ${formatTime(sync.data.started_at)}: ${sync.data.message}`,
        }

  return (
    <section>
      <h2>Review</h2>
      <p className="admin-hint">
        Run each step when you need it. No match is imported and no roster or Steam
        account changes until you approve it below.
      </p>
      <AdminStatusMessage status={status} />

      <div className="admin-card">
        <h3>Night Shift events</h3>
      <SyncStep step="events" label="Create upcoming events" onDone={reloadAll}>
        Adds the next three weeks of events from the schedule at the bottom of this page.
      </SyncStep>
      <SyncStep
        step="matches"
        label="Find matches"
        before={lastSearch}
        onDone={reloadAll}
      >
        Searches deadlock-api.com for private matches played by linked Steam accounts.
        The suggestions below are based on these matches too.
      </SyncStep>

      <AdminSelect
        label="Event"
        value={selectedId}
        onChange={setPickedId}
        placeholder={allEvents.length === 0 ? 'No events yet' : 'Choose an event'}
        options={allEvents.map((event) => ({
          value: String(event.id),
          label: `${event.name} (${new Date(event.starts_at).toLocaleDateString()})`,
        }))}
      />
      {selectedId !== '' && (
        <EventReview
          key={`${selectedId}:${version}`}
          eventId={Number(selectedId)}
          players={players.data ?? []}
          onChanged={() => void reloadLists()}
        />
      )}
      </div>

      <SuggestionList
        suggestions={suggestions.data ?? []}
        players={players.data ?? []}
        onRefreshed={reloadAll}
        onApprove={(row, choice) =>
          void resolve(
            send('POST', `/review/suggestions/${row.id}/approve`, choice),
            row.kind === 'account' ? 'Account linked' : 'Roster updated',
          )
        }
        onReject={(row) =>
          void resolve(send('POST', `/review/suggestions/${row.id}/reject`), 'Rejected')
        }
      />

      <ScheduleSettings
        schedules={schedules.data ?? []}
        onEventCreated={(event) => {
          setPickedId(String(event.id))
          void reloadLists()
        }}
        onChanged={() => void reloadAll()}
      />
    </section>
  )
}
