import { useEffect, useRef } from 'react'
import type { AdminStatus } from './status'

const OK_MS = 3500

/**
 * The outcome of the last action, pinned to the corner so it is visible however
 * far a table is scrolled. Errors stay until dismissed.
 */
export function AdminToast({
  status,
  onDismiss,
}: {
  status: AdminStatus | null
  onDismiss: () => void
}) {
  const dismiss = useRef(onDismiss)
  useEffect(() => {
    dismiss.current = onDismiss
  })
  useEffect(() => {
    if (status?.kind !== 'ok') {
      return
    }
    const timer = setTimeout(() => dismiss.current(), OK_MS)
    return () => clearTimeout(timer)
  }, [status])

  // The live region has to exist before its text does, to be announced.
  return (
    <div className="admin-toast-region" role="status">
      {status !== null && (
        <div className={`admin-toast admin-toast--${status.kind}`}>
          <span>{status.text}</span>
          <button type="button" aria-label="Dismiss" onClick={onDismiss}>
            ×
          </button>
        </div>
      )}
    </div>
  )
}
