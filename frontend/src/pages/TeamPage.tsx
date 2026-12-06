import { useParams } from 'react-router-dom'
import { TeamDisplay } from '../components/TeamDisplay'
import { useFetch } from '../hooks/useFetch'
import type { Team } from '../types'

export function TeamPage() {
  const { id } = useParams()
  const { data: team, error } = useFetch<Team>(`/teams/${id}`)

  if (error !== null) {
    return (
      <main>
        <p className="error">{error}</p>
      </main>
    )
  }
  if (team === null) {
    return (
      <main>
        <p>Loading…</p>
      </main>
    )
  }

  return (
    <main>
      <TeamDisplay id={team.id} name={team.name} players={team.players} kind="team" />
    </main>
  )
}