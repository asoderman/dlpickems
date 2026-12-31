import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PlayerAvatar } from '../components/PlayerAvatar'
import { SitePage } from '../components/SitePage'
import { TeamLogo } from '../components/TeamLogo'
import { useFetch } from '../hooks/useFetch'
import type { Player, StandIn, TeamSummary } from '../types'

const FREE_AGENTS = 'none'

export function PlayersPage() {
  const players = useFetch<Player[]>('/players')
  const teams = useFetch<TeamSummary[]>('/teams')
  const standIns = useFetch<StandIn[]>('/stand-ins')
  const [search, setSearch] = useState('')
  const [team, setTeam] = useState('')

  const teamsById = new Map((teams.data ?? []).map((row) => [row.id, row]))
  const standingInFor = new Map(
    (standIns.data ?? [])
      .filter((entry) => entry.status !== 'past')
      .map((entry) => [entry.player?.id, entry.team.name]),
  )
  const query = search.trim().toLowerCase()
  const shown = (players.data ?? [])
    .filter(
      (player) =>
        player.name.toLowerCase().includes(query) &&
        (team === '' || String(player.team_id ?? FREE_AGENTS) === team),
    )
    .toSorted((a, b) => a.name.localeCompare(b.name))

  return (
    <SitePage
      error={players.error ?? teams.error ?? standIns.error}
      loading={
        players.data === null || teams.data === null || standIns.data === null
      }
    >
      <h1>Players</h1>
      <div className="filters">
        <label>
          Name
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <label>
          Team
          <select value={team} onChange={(event) => setTeam(event.target.value)}>
            <option value="">All teams</option>
            {(teams.data ?? [])
              .toSorted((a, b) => a.name.localeCompare(b.name))
              .map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            <option value={FREE_AGENTS}>Free agents</option>
          </select>
        </label>
      </div>
      {shown.length === 0 ? (
        <p>No players found.</p>
      ) : (
        <ul className="card-grid">
          {shown.map((player) => (
            <li key={player.id}>
              <Link to={`/players/${player.id}`} className="card">
                <PlayerAvatar player={player} className="avatar" />
                <span className="card__text">
                  <strong>{player.name}</strong>
                  <small>
                    {player.team_id !== null ? (
                      <>
                        <TeamLogo url={teamsById.get(player.team_id)?.logo_url} />
                        {teamsById.get(player.team_id)?.name}
                      </>
                    ) : (
                      'Free Agent'
                    )}
                  </small>
                  {standingInFor.has(player.id) && (
                    <small>Standing in for {standingInFor.get(player.id)}</small>
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </SitePage>
  )
}
