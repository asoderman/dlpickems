import { useParams } from 'react-router-dom'
import { TeamDisplay } from '../components/TeamDisplay'
import { useFetch } from '../hooks/useFetch'
import type { UserTeam } from '../types'

export function UserTeamPage() {
  const { id } = useParams()
  const { data: userTeam, error } = useFetch<UserTeam>(`/user-teams/${id}`)

  if (error !== null) {
    return (
      <main>
        <p className="error">{error}</p>
      </main>
    )
  }
  if (userTeam === null) {
    return (
      <main>
        <p>Loading…</p>
      </main>
    )
  }

  return (
    <main>
      <TeamDisplay
        id={userTeam.id}
        name={userTeam.name}
        players={userTeam.players}
        kind="userteam"
      />
    </main>
  )
}