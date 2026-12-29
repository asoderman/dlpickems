import type { ComponentType } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import '../components/admin/admin.css'
import { AdminsTab } from '../components/admin/AdminsTab'
import { AdminNav } from '../components/admin/AdminNav'
import { ManageItemsTab } from '../components/admin/ManageItemsTab'
import { ManageMatchesTab } from '../components/admin/ManageMatchesTab'
import { ManagePlayersTab } from '../components/admin/ManagePlayersTab'
import { ManageScoringSchemesTab } from '../components/admin/ManageScoringSchemesTab'
import { ManageTeamsTab } from '../components/admin/ManageTeamsTab'
import { ManageTournamentsTab } from '../components/admin/ManageTournamentsTab'
import { ReviewTab } from '../components/admin/ReviewTab'
import { TestScoringTab } from '../components/admin/TestScoringTab'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { useSession } from '../hooks/useSession'

type Tab = { id: string; label: string; Content: ComponentType }

const REVIEW: Tab = { id: 'review', label: 'Review', Content: ReviewTab }

const GROUPS: { label: string; tabs: Tab[] }[] = [
  { label: 'Night Shift', tabs: [REVIEW] },
  {
    label: 'Manage',
    tabs: [
      { id: 'players', label: 'Players', Content: ManagePlayersTab },
      { id: 'teams', label: 'Teams', Content: ManageTeamsTab },
      { id: 'matches', label: 'Matches', Content: ManageMatchesTab },
      { id: 'tournaments', label: 'Tournaments', Content: ManageTournamentsTab },
    ],
  },
  {
    label: 'Scoring',
    tabs: [
      { id: 'scoring-schemes', label: 'Schemes', Content: ManageScoringSchemesTab },
      { id: 'items', label: 'Items', Content: ManageItemsTab },
      { id: 'test-scoring', label: 'Test scoring', Content: TestScoringTab },
    ],
  },
  {
    label: 'Access',
    tabs: [{ id: 'admins', label: 'Admins', Content: AdminsTab }],
  },
]

const TABS = GROUPS.flatMap((group) => group.tabs)

export function AdminPage() {
  const { user, loading, error } = useSession()
  if (user?.is_admin) {
    return <AdminTabs />
  }
  return (
    <SitePage error={error} loading={loading}>
      <h1>Admin</h1>
      {user === null ? (
        <SignInPrompt>Sign in with an admin account to continue.</SignInPrompt>
      ) : (
        <p>Your account doesn&apos;t have access to this page.</p>
      )}
      <Link to="/">← Back to site</Link>
    </SitePage>
  )
}

function AdminTabs() {
  const [params] = useSearchParams()
  const { id, Content } = TABS.find((tab) => tab.id === params.get('tab')) ?? REVIEW

  return (
    <main className="admin">
      <h1 className="visually-hidden">Admin</h1>
      <AdminNav groups={GROUPS} active={id} />
      <div className="admin-content">
        <Content />
      </div>
    </main>
  )
}
