import { Route, Routes } from 'react-router-dom'
import './App.css'
import { AdminPage } from './pages/AdminPage'
import { IndexPage } from './pages/IndexPage'
import { PlayerPage } from './pages/PlayerPage'
import { TeamPage } from './pages/TeamPage'
import { UserTeamPage } from './pages/UserTeamPage'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<IndexPage />} />
      <Route path="/admin" element={<AdminPage />} />
      <Route path="/players/:id" element={<PlayerPage />} />
      <Route path="/teams/:id" element={<TeamPage />} />
      <Route path="/user-teams/:id" element={<UserTeamPage />} />
    </Routes>
  )
}