import { Link } from 'react-router-dom'

export type AdminNavGroup = {
  label: string
  tabs: { id: string; label: string }[]
}

/** Sidebar listing the admin sections. The open one is kept in the URL. */
export function AdminNav({
  groups,
  active,
}: {
  groups: AdminNavGroup[]
  active: string
}) {
  return (
    <nav className="admin-nav" aria-label="Admin sections">
      <Link to="/" className="admin-nav__home">
        ← Back to site
      </Link>
      {groups.map((group) => (
        <div key={group.label} className="admin-nav__group">
          <span className="admin-nav__label">{group.label}</span>
          {group.tabs.map((tab) => (
            <Link
              key={tab.id}
              to={`?tab=${tab.id}`}
              className="admin-nav__tab"
              aria-current={tab.id === active ? 'page' : undefined}
            >
              {tab.label}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  )
}
