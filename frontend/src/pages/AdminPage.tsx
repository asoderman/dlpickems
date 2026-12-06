import { useState } from 'react'
import { AdminTabs, type AdminTab } from '../components/admin/AdminTabs'
import { ManageMatchesTab } from '../components/admin/ManageMatchesTab'
import { ManagePlayersTab } from '../components/admin/ManagePlayersTab'
import { ManageTeamsTab } from '../components/admin/ManageTeamsTab'
import { ManageTournamentsTab } from '../components/admin/ManageTournamentsTab'

const TABS: AdminTab[] = [
  { id: 'players', label: 'Manage Players' },
  { id: 'teams', label: 'Manage Teams' },
  { id: 'matches', label: 'Manage Matches' },
  { id: 'tournaments', label: 'Manage Tournaments' },
]

export function AdminPage() {
  const [activeTab, setActiveTab] = useState('players')

  return (
    <main>
      <h1>Admin</h1>
      <AdminTabs tabs={TABS} active={activeTab} onChange={setActiveTab} />
      {activeTab === 'players' && <ManagePlayersTab />}
      {activeTab === 'teams' && <ManageTeamsTab />}
      {activeTab === 'matches' && <ManageMatchesTab />}
      {activeTab === 'tournaments' && <ManageTournamentsTab />}
    </main>
  )
}
