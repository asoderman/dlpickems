import { Link, useParams } from 'react-router-dom'
import { useFetch } from '../hooks/useFetch'
import type { Match } from '../types'

/** TODO: show the players' stats; for now this is only a link target. */
export function MatchPage() {
  const { id } = useParams()
  const { data: match, error } = useFetch<Match>(`/matches/${id}`)

  if (error !== null) {
    return (
      <main>
        <p className="error">{error}</p>
      </main>
    )
  }
  if (match === null) {
    return (
      <main>
        <p>Loading…</p>
      </main>
    )
  }

  return (
    <main>
      <h1>
        <Link to={`/teams/${match.team1_id}`}>{match.team1_name}</Link> vs{' '}
        <Link to={`/teams/${match.team2_id}`}>{match.team2_name}</Link>
      </h1>
      <p>
        {new Date(match.date_played).toLocaleString(undefined, {
          dateStyle: 'medium',
          timeStyle: 'short',
        })}
      </p>
      <p>Match details are coming soon.</p>
    </main>
  )
}
