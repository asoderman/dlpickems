import { createContext, useContext } from 'react'
import type { SignedInUser } from '../types'

export type SessionState = {
  /** The signed-in user, or null when signed out. */
  user: SignedInUser | null
  /** Until the server has told who is signed in. */
  loading: boolean
  error: string | null
  signOut: () => Promise<void>
}

export const SessionContext = createContext<SessionState | null>(null)

/**
 * Who is signed in. This only decides what to show: the API checks every
 * request itself.
 */
export function useSession(): SessionState {
  const session = useContext(SessionContext)
  if (session === null) {
    throw new Error('useSession needs a SessionProvider')
  }
  return session
}
