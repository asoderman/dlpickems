import type { ReactNode } from 'react'
import './SitePage.css'

type SitePageProps = {
  /** Replaces the page when set. */
  error?: string | null
  /** Shows a loading message instead of the page. */
  loading?: boolean
  children: ReactNode
}

/** The dark shell of every public page except the draft. */
export function SitePage({ error = null, loading = false, children }: SitePageProps) {
  return (
    <main className="site-page">
      {error !== null ? (
        <p className="error">{error}</p>
      ) : loading ? (
        <p>Loading…</p>
      ) : (
        children
      )}
    </main>
  )
}
