import type { ComponentType } from 'react'
import { useSearchParams } from 'react-router-dom'
import './admin.css'
import { AdminsTab } from './AdminsTab'
import { AdminNav } from './AdminNav'
import { ManageDraftsTab } from './ManageDraftsTab'
import { ManageItemsTab } from './ManageItemsTab'
import { ManageMatchesTab } from './ManageMatchesTab'
import { ManagePlayersTab } from './ManagePlayersTab'
import { ManageScoringSchemesTab } from './ManageScoringSchemesTab'
import { ManageTeamsTab } from './ManageTeamsTab'
import { ManageTournamentsTab } from './ManageTournamentsTab'
import { PlayerValuesTab } from './PlayerValuesTab'
import { ReviewTab } from './ReviewTab'
import { TestScoringTab } from './TestScoringTab'
import { WeeklyDraftTab } from './WeeklyDraftTab'

type Tab = { id: string; label: string; Content: ComponentType }

const REVIEW: Tab = { id: 'review', label: 'Review', Content: ReviewTab }

const GROUPS: { label: string; tabs: Tab[] }[] = [
  {
    label: 'Night Shift',
    tabs: [
      REVIEW,
      { id: 'weekly-draft', label: 'Weekly draft', Content: WeeklyDraftTab },
    ],
  },
  {
    label: 'Manage',
    tabs: [
      { id: 'players', label: 'Players', Content: ManagePlayersTab },
      { id: 'teams', label: 'Teams', Content: ManageTeamsTab },
      { id: 'matches', label: 'Matches', Content: ManageMatchesTab },
      { id: 'tournaments', label: 'Tournaments', Content: ManageTournamentsTab },
      { id: 'drafts', label: 'Drafts', Content: ManageDraftsTab },
    ],
  },
  {
    label: 'Scoring',
    tabs: [
      { id: 'scoring-schemes', label: 'Schemes', Content: ManageScoringSchemesTab },
      { id: 'items', label: 'Items', Content: ManageItemsTab },
      { id: 'player-values', label: 'Player values', Content: PlayerValuesTab },
      { id: 'test-scoring', label: 'Test scoring', Content: TestScoringTab },
    ],
  },
  {
    label: 'Access',
    tabs: [{ id: 'admins', label: 'Admins', Content: AdminsTab }],
  },
]

const TABS = GROUPS.flatMap((group) => group.tabs)

/** Everything behind the admin sign-in. `AdminPage` loads it on demand. */
export default function AdminTabs() {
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
