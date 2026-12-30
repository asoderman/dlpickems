import { useState, type ReactNode } from 'react'
import { send } from '../../api'
import { AdminStatusMessage } from './AdminStatusMessage'
import { errorStatus, type AdminStatus } from './status'

/** One step of the sync: a button, what it does, and how it went. */
export function SyncStep({
  step,
  label,
  before = null,
  onDone,
  children,
}: {
  step: 'events' | 'matches' | 'accounts' | 'rosters'
  label: string
  /** Shown until the button is used, such as the last run's result. */
  before?: AdminStatus | null
  onDone: () => Promise<unknown>
  children: ReactNode
}) {
  const [running, setRunning] = useState(false)
  const [status, setStatus] = useState<AdminStatus | null>(null)

  async function run() {
    setRunning(true)
    try {
      const { message } = await send<{ message: string }>(
        'POST',
        `/review/sync/${step}`,
      )
      setStatus({ kind: 'ok', text: message })
    } catch (error) {
      setStatus(errorStatus(error))
    }
    await onDone()
    setRunning(false)
  }

  return (
    <>
      <p className="admin-step">
        <button type="button" disabled={running} onClick={() => void run()}>
          {running ? 'Working…' : label}
        </button>
        <span className="admin-muted">{children}</span>
      </p>
      <AdminStatusMessage status={status ?? before} />
    </>
  )
}
