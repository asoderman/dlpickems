import type { AdminStatus } from './status'

/** Render an admin operation status (ok/error) or nothing when null. */
export function AdminStatusMessage({ status }: { status: AdminStatus | null }) {
  if (status === null) {
    return null
  }
  return (
    <p className={status.kind === 'error' ? 'error' : 'admin-status'}>
      {status.text}
    </p>
  )
}