import { Link, useParams } from 'react-router-dom'
import { useFetch } from '../hooks/useFetch'
import type { Player } from '../types'

/** TODO: list the player's matches; for now this is only a link target. */
export function PlayerMatchesPage() {
  const { id } = useParams()
  const { data: player, error } = useFetch<Player>(`/players/${id}`)

  if (error !== null) {
    return (
      <main>
        <p className="error">{error}</p>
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

  return (
    <main>
      <h1>Recent Performance</h1>
      <p>
        <Link to={`/players/${player.id}`}>{player.name}</Link>
      </p>
      <p>Match history is coming soon.</p>
    </main>
  )
}
