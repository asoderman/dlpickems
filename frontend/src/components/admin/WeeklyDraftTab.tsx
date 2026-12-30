import { useState } from 'react'
import { send } from '../../api'
import { formatNumber } from '../../format'
import { useListFetch } from '../../hooks/useFetch'
import type { DraftSettings, WeekSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { AdminToast } from './AdminToast'
import { DeleteButton } from './DeleteButton'
import { formatTime } from './time'
import { useAdminAction } from './useAdminAction'

/** Admin tab for the draft's settings, and for scoring the weeks people drafted for. */
export function WeeklyDraftTab() {
  const settings = useListFetch<DraftSettings>('/draft/settings')
  const weeks = useListFetch<WeekSummary[]>('/weeks')
  const { status, run, dismiss } = useAdminAction()
  const [scoring, setScoring] = useState(false)

  async function score(week: WeekSummary, close = false) {
    setScoring(true)
    await run(
      async () => {
        await send('POST', `/weeks/${week.starts_on}/score${close ? '?close=true' : ''}`)
        await weeks.reload()
      },
      `${close ? 'Closed' : 'Scored'} the ${week.name.replace('Week', 'week')}`,
    )
    setScoring(false)
  }

  const columns: AdminTableColumn<WeekSummary>[] = [
    { header: 'Week', render: (week) => week.name },
    { header: 'Last event ends', render: (week) => formatTime(week.ends_at) },
    { header: 'Budget', render: (week) => formatNumber(week.budget) },
    { header: 'Teams drafted', render: (week) => week.teams },
    { header: 'Matches', render: (week) => week.matches },
    {
      header: 'Scores',
      render: (week) =>
        week.status !== 'locked' ? (
          <span className="admin-muted">Not locked yet</span>
        ) : (
          <span className="admin-actions">
            {week.scored_at === null ? (
              'Not scored'
            ) : week.outdated ? (
              <span className="admin-warning">Outdated</span>
            ) : week.closed ? (
              'Scored'
            ) : (
              'Scored so far'
            )}
            {!week.closed && week.missing.length > 0 && (
              <span className="admin-warning">
                Waiting for matches: {week.missing.join(', ')}
              </span>
            )}
            <button
              type="button"
              disabled={scoring || week.matches === 0}
              onClick={() => void score(week)}
            >
              {week.scored_at === null ? 'Score' : 'Score again'}
            </button>
            {!week.closed &&
              week.missing.length > 0 &&
              new Date(week.ends_at) <= new Date() && (
                <DeleteButton
                  label="Close"
                  name={week.name.replace('Week', 'the week')}
                  onDelete={() => score(week, true)}
                >
                  For a cancelled Night Shift, or matches that can&apos;t be imported (
                  {week.missing.join(', ')}). Teams keep the points they have without
                  them, and the next draft opens.
                </DeleteButton>
              )}
          </span>
        ),
    },
  ]

  return (
    <section>
      <h2>Weekly draft</h2>
      <div className="admin-card">
        <h3>Settings</h3>
        <p className="admin-hint">
          A week keeps the budget it had when the first person started drafting. The lock
          applies at once.
        </p>
        {settings.error !== null && <p className="error">{settings.error}</p>}
        {settings.data !== null && (
          <SettingsForm
            key={JSON.stringify(settings.data)}
            settings={settings.data}
            onSave={(changes) =>
              void run(async () => {
                await send('PATCH', '/draft/settings', changes)
                await settings.reload()
              }, 'Saved the settings')
            }
          />
        )}
      </div>
      <div className="admin-card">
        <h3>Weeks</h3>
        <p className="admin-hint">
          Import a week&apos;s matches, then score it here. Once every region&apos;s grand
          final is decided and the week is scored, the next draft opens. Its finalists
          are entered in their region&apos;s next Night Shift, unless you already entered
          teams there.
        </p>
        {weeks.error !== null && <p className="error">{weeks.error}</p>}
        {weeks.data?.length === 0 && <p>Nobody has drafted yet.</p>}
        {weeks.data !== null && weeks.data.length > 0 && (
          <AdminTable columns={columns} rows={weeks.data} rowKey={(week) => week.starts_on} />
        )}
      </div>
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}

function SettingsForm({
  settings,
  onSave,
}: {
  settings: DraftSettings
  onSave: (settings: DraftSettings) => void
}) {
  const [budget, setBudget] = useState(String(settings.budget))
  const [lock, setLock] = useState(String(settings.lock_minutes))
  const [channel, setChannel] = useState(settings.twitch_channel)
  return (
    <form
      className="admin-row"
      onSubmit={(event) => {
        event.preventDefault()
        onSave({
          budget: Number(budget),
          lock_minutes: Number(lock),
          twitch_channel: channel,
        })
      }}
    >
      <AdminField
        label="Budget (souls)"
        type="number"
        value={budget}
        onChange={setBudget}
      />
      <AdminField
        label="Lock (minutes after the first event starts)"
        type="number"
        value={lock}
        onChange={setLock}
      />
      <AdminField label="Twitch channel" value={channel} onChange={setChannel} />
      <button
        type="submit"
        className="admin-primary"
        disabled={budget === '' || lock === '' || channel.trim() === ''}
      >
        Save
      </button>
    </form>
  )
}
