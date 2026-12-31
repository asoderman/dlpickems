import { Route, Routes, useLocation } from 'react-router-dom'
import './App.css'
import { ErrorBoundary } from './components/ErrorBoundary'
import { SiteLayout } from './components/SiteLayout'
import { AdminPage } from './pages/AdminPage'
import { DemoPage } from './pages/DemoPage'
import { DraftPage } from './pages/DraftPage'
import { HomePage } from './pages/HomePage'
import { LeaderboardsPage } from './pages/LeaderboardsPage'
import { MatchesPage } from './pages/MatchesPage'
import { MatchPage } from './pages/MatchPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { PlayerMatchesPage } from './pages/PlayerMatchesPage'
import { PlayerPage } from './pages/PlayerPage'
import { PlayersPage } from './pages/PlayersPage'
import { PlayerWeekPage } from './pages/PlayerWeekPage'
import { ResultsPage } from './pages/ResultsPage'
import { TeamPage } from './pages/TeamPage'
import { TeamsPage } from './pages/TeamsPage'
import { UserTeamPage } from './pages/UserTeamPage'

export default function App() {
  const { pathname } = useLocation()
  return (
    <ErrorBoundary path={pathname}>
      <Routes>
        {/* The admin pages have their own sidebar. */}
        <Route path="/admin" element={<AdminPage />} />
        <Route element={<SiteLayout />}>
          <Route path="/" element={<HomePage />} />
          <Route path="/draft" element={<DraftPage />} />
          <Route path="/demo" element={<DemoPage />} />
          <Route path="/leaderboards" element={<LeaderboardsPage />} />
          <Route path="/results" element={<ResultsPage />} />
          <Route path="/matches" element={<MatchesPage />} />
          <Route path="/matches/:id" element={<MatchPage />} />
          <Route path="/players" element={<PlayersPage />} />
          <Route path="/players/:id" element={<PlayerPage />} />
          <Route path="/players/:id/matches" element={<PlayerMatchesPage />} />
          <Route path="/players/:id/weeks/:week" element={<PlayerWeekPage />} />
          <Route path="/teams" element={<TeamsPage />} />
          <Route path="/teams/:id" element={<TeamPage />} />
          <Route path="/user-teams/:id" element={<UserTeamPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </ErrorBoundary>
  )
}
