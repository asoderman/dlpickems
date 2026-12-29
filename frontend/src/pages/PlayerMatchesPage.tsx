import { Link, useParams } from 'react-router-dom'
import { PlayerMatchTable } from '../components/PlayerMatchTable'
import { SitePage } from '../components/SitePage'
import { useFetch } from '../hooks/useFetch'
import type { Player, PlayerMatch } from '../types'

export function PlayerMatchesPage() {
  const { id } = useParams()
  const { data: player, error } = useFetch<Player>(`/players/${id}`)
  const matches = useFetch<PlayerMatch[]>(`/players/${id}/matches`)

  return (
    <SitePage
      error={error ?? matches.error}
      loading={player === null || matches.data === null}
    >
      <h1>Match History</h1>
      <p className="site-page__subtitle">
        <Link to={`/players/${id}`}>{player?.name}</Link>
      </p>
      <PlayerMatchTable matches={matches.data ?? []} />
    </SitePage>
  )
}
