import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useSession } from '../hooks/useSession'
import { SignInLink } from './SignIn'
import './SiteLayout.css'

/** `signedIn` limits a link to visitors who are, or who aren't. */
const LINKS: { to: string; label: string; signedIn?: boolean }[] = [
  { to: '/', label: 'Home' },
  { to: '/draft', label: 'Draft', signedIn: true },
  { to: '/demo', label: 'Demo Draft', signedIn: false },
  { to: '/results', label: 'Previous results', signedIn: true },
  { to: '/leaderboards', label: 'Leaderboards' },
  { to: '/players', label: 'Players' },
  { to: '/teams', label: 'Teams' },
  { to: '/matches', label: 'Matches' },
  // Less prominent for those who can draft for real.
  { to: '/demo', label: 'Demo Draft', signedIn: true },
]

const CONTACT_EMAIL = 'pickems@sl.zyxwv.net'

/** Every public page, with the menu that slides in from the left. */
export function SiteLayout() {
  const { user } = useSession()
  const [open, setOpen] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)

  // Close on any page change, including the browser's Back and Forward.
  const { key } = useLocation()
  const [lastKey, setLastKey] = useState(key)
  if (key !== lastKey) {
    setLastKey(key)
    setOpen(false)
  }

  useEffect(() => {
    if (!open) {
      return
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        toggle.current?.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open])

  return (
    <>
      <div className="site-menu" data-open={open}>
        <div className="site-menu__backdrop" onClick={() => setOpen(false)} />
        <button
          ref={toggle}
          type="button"
          className="site-menu__toggle"
          aria-label="Menu"
          aria-expanded={open}
          aria-controls="site-menu"
          onClick={() => setOpen(!open)}
        >
          <span />
          <span />
          <span />
        </button>
        <nav id="site-menu" className="site-menu__panel" aria-label="Site">
          {LINKS.filter(
            ({ signedIn }) => signedIn === undefined || signedIn === (user !== null),
          ).map(({ to, label }) => (
            <NavLink key={to} to={to} end={to === '/'} onClick={() => setOpen(false)}>
              {label}
            </NavLink>
          ))}
          <AccountMenu />
          <p className="site-menu__legal">
            Fan-made and not affiliated with or endorsed by Valve. Deadlock and all in-game
            assets are property of Valve Corporation.
          </p>
          <a
            className="site-menu__contact"
            href={`mailto:${CONTACT_EMAIL}`}
            title={CONTACT_EMAIL}
          >
            Contact
          </a>
          <span className="site-menu__version">v{__APP_VERSION__}</span>
        </nav>
      </div>
      <Outlet />
    </>
  )
}

/** Who is signed in, at the bottom of the menu. */
function AccountMenu() {
  const { user, loading, signOut } = useSession()
  const [error, setError] = useState<string | null>(null)

  if (loading) {
    return null
  }
  return (
    <div className="site-menu__account">
      {user === null ? (
        <SignInLink />
      ) : (
        <>
          {user.is_admin && <NavLink to="/admin">Admin</NavLink>}
          <span className="site-menu__user">{user.display_name ?? 'Signed in'}</span>
          <button
            type="button"
            className="site-menu__sign-out"
            onClick={() => {
              signOut().catch((err: unknown) =>
                setError(err instanceof Error ? err.message : String(err)),
              )
            }}
          >
            Sign out
          </button>
          {error !== null && <p className="error">{error}</p>}
        </>
      )}
    </div>
  )
}
