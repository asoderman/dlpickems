import { Link } from 'react-router-dom'
import { Placeholder } from '../components/Placeholder'
import { SitePage } from '../components/SitePage'
import { TeamLogo } from '../components/TeamLogo'
import { useFetch } from '../hooks/useFetch'
import type { Player, TeamDetailsRow, TeamSummary } from '../types'

export function TeamsPage() {
  const teams = useFetch<TeamSummary[]>('/teams')
  const details = useFetch<TeamDetailsRow[]>('/teams/details')
  const players = useFetch<Player[]>('/players')

  const regions = new Map(details.data?.map((row) => [row.team_id, row.region]))
  const describe = (teamId: number) => {
    const size = players.data?.filter((player) => player.team_id === teamId).length
    return [regions.get(teamId), `${size} ${size === 1 ? 'player' : 'players'}`]
      .filter(Boolean)
      .join(' · ')
  }

  return (
    <SitePage
      error={teams.error ?? details.error ?? players.error}
      loading={teams.data === null || details.data === null || players.data === null}
    >
      <h1>Teams</h1>
      {teams.data?.length === 0 && <p>No teams yet.</p>}
      <ul className="card-grid">
        {teams.data
          ?.toSorted((a, b) => a.name.localeCompare(b.name))
          .map((team) => (
            <li key={team.id}>
              <Link to={`/teams/${team.id}`} className="card">
                {team.logo_url === null ? (
                  <Placeholder text={team.name} className="avatar" />
                ) : (
                  <TeamLogo url={team.logo_url} className="card__logo" />
                )}
                <span className="card__text">
                  <strong>{team.name}</strong>
                  <small>{describe(team.id)}</small>
                </span>
              </Link>
            </li>
          ))}
      </ul>
    </SitePage>
  )
}
