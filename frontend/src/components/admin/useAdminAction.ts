import { useState } from 'react'
import type { AdminStatus } from './error'
import { errorStatus } from './request'

/** Do some work, then report `done` or the error. Resolves to whether it worked. */
export type RunAction = (work: () => Promise<unknown>, done: string) => Promise<boolean>

/** Runs admin writes and keeps the outcome for an `AdminToast`. */
export function useAdminAction() {
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const run: RunAction = async (work, done) => {
    try {
      await work()
      setStatus({ kind: 'ok', text: done })
      return true
    } catch (error) {
      setStatus(errorStatus(error))
      return false
    }
  }

  return { status, run, dismiss: () => setStatus(null) }
}
