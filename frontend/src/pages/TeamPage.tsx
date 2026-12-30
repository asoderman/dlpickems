import { useParams } from 'react-router-dom'
import { MatchList } from '../components/MatchList'
import { PlayerCard } from '../components/PlayerCard'
import { SitePage } from '../components/SitePage'
import { TeamLogo } from '../components/TeamLogo'
import { useFetch } from '../hooks/useFetch'
import { formatRecord, wonBy } from '../record'
import type { MatchSummary, Team, TeamDetails } from '../types'

export function TeamPage() {
  const { id } = useParams()
  const { data: team, error } = useFetch<Team>(`/teams/${id}`)
  const details = useFetch<TeamDetails>(`/teams/${id}/details`)
  const matchesFetch = useFetch<MatchSummary[]>(`/teams/${id}/matches`)
  const matches = matchesFetch.data

  if (team === null || details.data === null || matches === null) {
    return (
      <SitePage error={error ?? details.error ?? matchesFetch.error} loading>
        {null}
      </SitePage>
    )
  }

  const record = formatRecord(matches.map((match) => wonBy(match, team.id)))
  return (
    <SitePage>
      <h1>
        <TeamLogo url={team.logo_url} />
        {team.name}
      </h1>
      <p className="site-page__subtitle">
        {[details.data.region, `Win – Loss: ${record}`].filter(Boolean).join(' · ')}
      </p>
      <section>
        <h2>Roster</h2>
        {team.players.length === 0 ? (
          <p>No players.</p>
        ) : (
          <ul className="team-display__players">
            {team.players.map((player) => (
              <li key={player.id}>
                <PlayerCard player={player} />
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <h2>Matches</h2>
        {matches.length === 0 ? (
          <p>No matches yet.</p>
        ) : (
          <MatchList matches={matches} teamId={team.id} />
        )}
      </section>
    </SitePage>
  )
}
