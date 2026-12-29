import { useMemo, type ReactNode } from 'react'
import { apiFetch } from '../api'
import { useFetch } from '../hooks/useFetch'
import { SessionContext, type SessionState } from '../hooks/useSession'
import type { SignedInUser } from '../types'

async function signOut() {
  const response = await apiFetch('/auth/logout', { method: 'POST' })
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`)
  }
  // A full load, so nothing of theirs stays on screen.
  window.location.assign('/')
}

export function SessionProvider({ children }: { children: ReactNode }) {
  // Null data can also mean signed out, so `loaded` tells when it is known.
  const { data, error, loaded } = useFetch<SignedInUser | null>('/auth/me')
  const session = useMemo<SessionState>(
    () => ({ user: data, loading: !loaded, error, signOut }),
    [data, error, loaded],
  )
  return <SessionContext value={session}>{children}</SessionContext>
}
