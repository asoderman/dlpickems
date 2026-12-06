import { useParams } from 'react-router-dom'
import { Placeholder } from '../components/Placeholder'
import { useFetch } from '../hooks/useFetch'
import type { Player, Team } from '../types'

export function PlayerPage() {
  const { id } = useParams()
  const { data: player, error } = useFetch<Player>(`/players/${id}`)
  const teamUrl = player?.team_id != null ? `/teams/${player.team_id}` : null
  const teamFetch = useFetch<Team>(teamUrl)

  const errorMessage = error ?? teamFetch.error
  if (errorMessage !== null) {
    return (
      <main>
        <p className="error">{errorMessage}</p>
      </main>
    )
  }
  if (player === null) {
    return (
      <main>
        <p>Loading…</p>
      </main>
    )
  }

  const hasTeam = player.team_id !== null
  const teamName =
    player.team_id === null ? 'Free Agent' : (teamFetch.data?.name ?? null)

  return (
    <main>
      <h1>{player.name}</h1>
      {(!hasTeam || teamName !== null) && (
        <p className="player-page__team">{teamName ?? '…'}</p>
      )}
      <Placeholder text={player.name} width={128} height={128} />
    </main>
  )
}