import { Link, useParams } from 'react-router-dom'
import { ItemIcon } from '../components/ItemIcon'
import { PlayerAvatar } from '../components/PlayerAvatar'
import { SitePage } from '../components/SitePage'
import { MAX_TEAM_SIZE } from '../constants'
import { formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import { summarizeEffect } from '../itemEffects'
import type { DraftedPlayer, TeamSummary, UserTeam } from '../types'

/** TODO: show the points each player scored, once scoring is done. */
export function UserTeamPage() {
  const { id } = useParams()
  const { data: userTeam, error } = useFetch<UserTeam>(`/user-teams/${id}`)
  const teams = useFetch<TeamSummary[]>('/teams')

  if (userTeam === null || teams.data === null) {
    return (
      <SitePage error={error ?? teams.error} loading>
        {null}
      </SitePage>
    )
  }

  const teamNames = new Map(teams.data.map((team) => [team.id, team.name]))
  return (
    <SitePage>
      <h1>{userTeam.name}</h1>
      <p className="site-page__subtitle">
        {userTeam.players.length} of {MAX_TEAM_SIZE} players drafted
      </p>
      <ul className="drafted-list">
        {userTeam.players.map((player) => (
          <DraftedRow
            key={player.id}
            player={player}
            teamName={
              player.team_id !== null ? teamNames.get(player.team_id) : undefined
            }
          />
        ))}
      </ul>
    </SitePage>
  )
}

type DraftedRowProps = { player: DraftedPlayer; teamName: string | undefined }

function DraftedRow({ player, teamName }: DraftedRowProps) {
  return (
    <li className="drafted-list__row">
      <Link to={`/players/${player.id}`} className="drafted-list__player">
        <PlayerAvatar player={player} className="avatar" />
        <span className="card__text">
          <strong>{player.name}</strong>
          <small>{teamName ?? 'Free Agent'}</small>
          {player.price !== null && <small>Price: {formatNumber(player.price)}</small>}
        </span>
      </Link>
      {player.items.length === 0 ? (
        <p className="drafted-list__items">No items</p>
      ) : (
        <ul className="drafted-list__items">
          {player.items.map((item) => (
            <li key={item.id}>
              <ItemIcon item={item} />
              <span className="card__text">
                <strong>{item.name}</strong>
                <small>
                  {item.effects.map(summarizeEffect).join('; ') ||
                    'No effect on scoring'}
                </small>
              </span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}
