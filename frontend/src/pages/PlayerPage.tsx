import { Link, useParams } from 'react-router-dom'
import { HeroIcon } from '../components/HeroIcon'
import { PlayerAvatar } from '../components/PlayerAvatar'
import { PlayerMatchTable } from '../components/PlayerMatchTable'
import { SitePage } from '../components/SitePage'
import { StatTiles } from '../components/StatTiles'
import { TeamLogo } from '../components/TeamLogo'
import { formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import { formatRecord } from '../record'
import type { Player, PlayerMatch, Team } from '../types'

const RECENT_MATCHES = 5
const TOP_HEROES = 3

/** Averages per match. */
function summarize(matches: PlayerMatch[]) {
  const average = (stat: (match: PlayerMatch) => number, decimals = 0) =>
    formatNumber(
      matches.reduce((sum, match) => sum + stat(match), 0) / matches.length,
      decimals,
    )
  return [
    { label: 'Kills', value: average((match) => match.kills, 1) },
    { label: 'Deaths', value: average((match) => match.deaths, 1) },
    { label: 'Assists', value: average((match) => match.assists, 1) },
    { label: 'Damage', value: average((match) => match.player_damage) },
    { label: 'Healing', value: average((match) => match.healing) },
    { label: 'Souls', value: average((match) => match.net_worth) },
  ]
}

/** Most played first; ties go to the hero played last. */
function topHeroes(matches: PlayerMatch[]) {
  const heroes = new Map<number, { id: number; name: string | null; games: number }>()
  for (const { hero_id, hero } of matches) {
    if (hero_id !== null) {
      const games = (heroes.get(hero_id)?.games ?? 0) + 1
      heroes.set(hero_id, { id: hero_id, name: hero, games })
    }
  }
  return [...heroes.values()]
    .toSorted((a, b) => b.games - a.games)
    .slice(0, TOP_HEROES)
}

export function PlayerPage() {
  const { id } = useParams()
  const { data: player, error } = useFetch<Player>(`/players/${id}`)
  const teamId = player?.team_id ?? null
  const team = useFetch<Team>(teamId !== null ? `/teams/${teamId}` : null)
  const matchesFetch = useFetch<PlayerMatch[]>(`/players/${id}/matches`)
  const matches = matchesFetch.data

  if (player === null || matches === null) {
    return (
      <SitePage error={error ?? matchesFetch.error} loading>
        {null}
      </SitePage>
    )
  }

  const heroes = topHeroes(matches)
  return (
    <SitePage error={team.error}>
      <header className="profile">
        <PlayerAvatar player={player} className="avatar" />
        <div>
          <h1>{player.name}</h1>
          <p className="site-page__subtitle">
            {teamId !== null ? (
              <Link to={`/teams/${teamId}`}>
                <TeamLogo url={team.data?.logo_url} />
                {team.data?.name ?? '…'}
              </Link>
            ) : (
              'Free Agent'
            )}
            {matches.length > 0 &&
              ` · Win – Loss: ${formatRecord(matches.map((match) => match.won))}`}
          </p>
        </div>
      </header>
      {matches.length > 0 && (
        <section>
          <h2>Average per match</h2>
          <StatTiles stats={summarize(matches)} />
        </section>
      )}
      {heroes.length > 0 && (
        <section>
          <h2>Most played heroes</h2>
          <ul className="hero-list">
            {heroes.map((hero) => (
              <li key={hero.id}>
                <HeroIcon heroId={hero.id} name={hero.name} className="hero-icon" />
                <span>
                  {hero.name ?? 'Unknown hero'}
                  <small>
                    {hero.games} {hero.games === 1 ? 'match' : 'matches'}
                  </small>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>Recent matches</h2>
        <PlayerMatchTable matches={matches.slice(0, RECENT_MATCHES)} />
        {matches.length > RECENT_MATCHES && (
          <p>
            <Link to={`/players/${player.id}/matches`}>
              All {matches.length} matches
            </Link>
          </p>
        )}
      </section>
    </SitePage>
  )
}
