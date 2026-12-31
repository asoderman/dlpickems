import { useState } from 'react'
import { errorStatus, type AdminStatus } from './status'

/**
 * Do some work, then report `done` or the error. Resolves to whether it worked. `done`
 * can be a function of what the work returned.
 */
export type RunAction = <T>(
  work: () => Promise<T>,
  done: string | ((result: T) => string),
) => Promise<boolean>

/** Runs admin writes and keeps the outcome for an `AdminToast`. */
export function useAdminAction() {
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const run: RunAction = async (work, done) => {
    try {
      const result = await work()
      setStatus({ kind: 'ok', text: typeof done === 'string' ? done : done(result) })
      return true
    } catch (error) {
      setStatus(errorStatus(error))
      return false
    }
  }

  return { status, run, dismiss: () => setStatus(null) }
}
