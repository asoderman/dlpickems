import type { ComponentType } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ManageTeamsTab } from './ManageTeamsTab'
import { RosterMoves } from './RosterMoves'
import { StandIns } from './StandIns'

type View = { id: string; label: string; Content: ComponentType }

const MANAGE: View = { id: 'manage', label: 'Manage teams', Content: ManageTeamsTab }

const VIEWS: View[] = [
  MANAGE,
  { id: 'stand-ins', label: 'Stand-ins', Content: StandIns },
  { id: 'roster-moves', label: 'Roster moves', Content: RosterMoves },
]

/** Admin tab for teams and who plays for them. The open view is kept in the URL. */
export function TeamsTab() {
  const [params] = useSearchParams()
  const { id, Content } = VIEWS.find((view) => view.id === params.get('view')) ?? MANAGE

  return (
    <>
      <nav className="admin-views" aria-label="Teams">
        {VIEWS.map((view) => (
          <Link
            key={view.id}
            to={view === MANAGE ? '?tab=teams' : `?tab=teams&view=${view.id}`}
            aria-current={view.id === id ? 'page' : undefined}
          >
            {view.label}
          </Link>
        ))}
      </nav>
      <Content />
    </>
  )
}
