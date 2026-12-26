import { useState } from 'react'
import { AdminTabs, type AdminTab } from '../components/admin/AdminTabs'
import { ManageItemsTab } from '../components/admin/ManageItemsTab'
import { ManageMatchesTab } from '../components/admin/ManageMatchesTab'
import { ManagePlayersTab } from '../components/admin/ManagePlayersTab'
import { ManageScoringSchemesTab } from '../components/admin/ManageScoringSchemesTab'
import { ManageTeamsTab } from '../components/admin/ManageTeamsTab'
import { ManageTournamentsTab } from '../components/admin/ManageTournamentsTab'
import { ReviewTab } from '../components/admin/ReviewTab'
import { TestScoringTab } from '../components/admin/TestScoringTab'

const TABS: AdminTab[] = [
  { id: 'review', label: 'Review' },
  { id: 'players', label: 'Manage Players' },
  { id: 'teams', label: 'Manage Teams' },
  { id: 'matches', label: 'Manage Matches' },
  { id: 'tournaments', label: 'Manage Tournaments' },
  { id: 'scoring-schemes', label: 'Scoring Schemes' },
  { id: 'items', label: 'Items' },
  { id: 'test-scoring', label: 'Test Scoring' },
]

export function AdminPage() {
  const [activeTab, setActiveTab] = useState('review')

  return (
    <main>
      <h1>Admin</h1>
      <AdminTabs tabs={TABS} active={activeTab} onChange={setActiveTab} />
      {activeTab === 'review' && <ReviewTab />}
      {activeTab === 'players' && <ManagePlayersTab />}
      {activeTab === 'teams' && <ManageTeamsTab />}
      {activeTab === 'matches' && <ManageMatchesTab />}
      {activeTab === 'tournaments' && <ManageTournamentsTab />}
      {activeTab === 'scoring-schemes' && <ManageScoringSchemesTab />}
      {activeTab === 'items' && <ManageItemsTab />}
      {activeTab === 'test-scoring' && <TestScoringTab />}
    </main>
  )
}
