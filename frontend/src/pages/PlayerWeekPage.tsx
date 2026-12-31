import { Link, useParams } from 'react-router-dom'
import { PlayerMatchTable } from '../components/PlayerMatchTable'
import { SitePage } from '../components/SitePage'
import { useFetch } from '../hooks/useFetch'
import type { Player, PlayerWeek } from '../types'

/** The matches behind a player's score of one week. */
export function PlayerWeekPage() {
  const { id, week } = useParams()
  const { data: player, error } = useFetch<Player>(`/players/${id}`)
  const played = useFetch<PlayerWeek>(`/players/${id}/weeks/${week}`)

  return (
    <SitePage
      error={error ?? played.error}
      loading={player === null || played.data === null}
    >
      <h1>{played.data?.week_name}</h1>
      <p className="site-page__subtitle">
        Matches that count for <Link to={`/players/${id}`}>{player?.name}</Link>
      </p>
      <PlayerMatchTable matches={played.data?.matches ?? []} />
      <p>
        <Link to={`/players/${id}/matches`}>All matches</Link>
      </p>
    </SitePage>
  )
}
