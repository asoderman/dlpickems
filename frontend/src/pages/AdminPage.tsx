import type { ComponentType } from 'react'
import { useSearchParams } from 'react-router-dom'
import '../components/admin/admin.css'
import { AdminNav } from '../components/admin/AdminNav'
import { ManageItemsTab } from '../components/admin/ManageItemsTab'
import { ManageMatchesTab } from '../components/admin/ManageMatchesTab'
import { ManagePlayersTab } from '../components/admin/ManagePlayersTab'
import { ManageScoringSchemesTab } from '../components/admin/ManageScoringSchemesTab'
import { ManageTeamsTab } from '../components/admin/ManageTeamsTab'
import { ManageTournamentsTab } from '../components/admin/ManageTournamentsTab'
import { ReviewTab } from '../components/admin/ReviewTab'
import { TestScoringTab } from '../components/admin/TestScoringTab'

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
]

const TABS = GROUPS.flatMap((group) => group.tabs)

export function AdminPage() {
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
