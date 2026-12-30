import { useState } from 'react'
import { send } from '../../api'
import type { Region } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import { errorStatus, type AdminStatus } from './status'
import { REGION_OPTIONS } from './regions'
import type { EventSchedule, EventSummary } from './types'

/** The weekly slot for each region, and a form for adding a past event. */
export function ScheduleSettings({
  schedules,
  onEventCreated,
  onChanged,
}: {
  schedules: EventSchedule[]
  onEventCreated: (event: EventSummary) => void
  onChanged: () => void
}) {
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const [region, setRegion] = useState<string>('NA')
  const [number, setNumber] = useState('')
  const [day, setDay] = useState('')

  async function save(name: Region, changes: Partial<EventSchedule>) {
    try {
      await send('PATCH', `/review/schedules/${name}`, changes)
      setStatus({ kind: 'ok', text: `Saved ${name} schedule` })
      onChanged()
    } catch (error) {
      setStatus(errorStatus(error))
    }
  }

  async function createEvent() {
    try {
      const event = await send<EventSummary>('POST', '/review/events', {
        region: region as Region,
        series_number: Number(number),
        day,
      })
      setStatus({ kind: 'ok', text: `Added ${event.name}` })
      setNumber('')
      setDay('')
      onEventCreated(event)
    } catch (error) {
      setStatus(errorStatus(error))
    }
  }

  return (
    <details className="admin-card">
      <summary>Schedule and past events</summary>
      <p className="admin-hint">
        Only matches that start inside a region&apos;s window are considered. Changing
        the time or length also moves upcoming events, except ones whose times you
        edited.
      </p>
      {schedules.map((schedule) => (
        <ScheduleRow
          key={JSON.stringify(schedule)}
          schedule={schedule}
          onSave={(changes) => void save(schedule.region, changes)}
        />
      ))}

      <h4>Add an event</h4>
      <div className="admin-row">
        <AdminSelect
          label="Region"
          value={region}
          onChange={setRegion}
          options={REGION_OPTIONS}
        />
        <AdminField label="Number" type="number" value={number} onChange={setNumber} />
        <AdminField label="Date" type="date" value={day} onChange={setDay} />
        <button
          type="button"
          disabled={number === '' || day === ''}
          onClick={() => void createEvent()}
        >
          Add
        </button>
      </div>
      <AdminStatusMessage status={status} />
    </details>
  )
}

function ScheduleRow({
  schedule,
  onSave,
}: {
  schedule: EventSchedule
  onSave: (changes: Partial<EventSchedule>) => void
}) {
  // Only edited fields are sent, so a save can't undo what a sync changed.
  const [changes, setChanges] = useState<Partial<EventSchedule>>({})
  const draft = { ...schedule, ...changes }
  const set = (patch: Partial<EventSchedule>) => setChanges({ ...changes, ...patch })

  return (
    <div className="admin-row">
      <strong className="admin-row__title">{schedule.region}</strong>
      <AdminField
        label="Start"
        type="time"
        value={draft.start_time}
        onChange={(start_time) => set({ start_time })}
      />
      <AdminField
        label="Length (minutes)"
        type="number"
        value={String(draft.duration_minutes)}
        onChange={(value) => set({ duration_minutes: Number(value) })}
      />
      <AdminField
        label="Time zone"
        value={draft.timezone}
        onChange={(timezone) => set({ timezone })}
      />
      <AdminField
        label="Next event to create"
        type="date"
        value={draft.next_date}
        onChange={(next_date) => set({ next_date })}
      />
      <AdminField
        label="Its number"
        type="number"
        value={String(draft.next_number)}
        onChange={(value) => set({ next_number: Number(value) })}
      />
      <AdminField
        label="Deadfrag link"
        value={draft.deadfrag_url ?? ''}
        onChange={(value) => set({ deadfrag_url: value === '' ? null : value })}
      />
      <label className="admin-check">
        <input
          type="checkbox"
          checked={draft.active}
          onChange={(e) => set({ active: e.target.checked })}
        />
        Create events
      </label>
      <button type="button" onClick={() => onSave(changes)}>
        Save
      </button>
    </div>
  )
}
