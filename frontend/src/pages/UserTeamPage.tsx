import { Link, useParams } from 'react-router-dom'
import { ItemIcon } from '../components/ItemIcon'
import { PlayerAvatar } from '../components/PlayerAvatar'
import { SitePage } from '../components/SitePage'
import { Souls } from '../components/Souls'
import { StatTiles } from '../components/StatTiles'
import { MAX_TEAM_SIZE } from '../constants'
import { formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import { summarizeEffect } from '../itemEffects'
import type { DraftedPlayer, TeamSummary, UserTeam } from '../types'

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
      <h1>{userTeam.owner_name ?? userTeam.name}</h1>
      <p className="site-page__subtitle">
        {userTeam.week_name !== null && `${userTeam.week_name} · `}
        {userTeam.hidden
          ? 'Players are hidden until teams lock'
          : `${userTeam.players.length} of ${MAX_TEAM_SIZE} players drafted`}
      </p>
      {userTeam.score !== null && (
        <StatTiles
          stats={[{ label: 'Points', value: formatNumber(userTeam.score, 2) }]}
        />
      )}
      <ul className="drafted-list">
        {userTeam.players.map((player) => (
          <DraftedRow
            key={player.slot_id}
            player={player}
            points={
              userTeam.breakdown.find((row) => row.slot_id === player.slot_id)?.total
            }
            teamName={
              player.team_id !== null ? teamNames.get(player.team_id) : undefined
            }
          />
        ))}
      </ul>
    </SitePage>
  )
}

type DraftedRowProps = {
  player: DraftedPlayer
  teamName: string | undefined
  /** Undefined until the week is scored. */
  points: number | undefined
}

function DraftedRow({ player, teamName, points }: DraftedRowProps) {
  const summary = (
    <>
      <PlayerAvatar player={player} className="avatar" />
      <span className="card__text">
        <strong>{player.name}</strong>
        {player.id !== null && <small>{teamName ?? 'Free Agent'}</small>}
        {player.price !== null && (
          <small>
            Price: <Souls amount={player.price} />
          </small>
        )}
      </span>
    </>
  )
  return (
    <li className="drafted-list__row">
      {player.id === null ? (
        <div className="drafted-list__player">{summary}</div>
      ) : (
        <Link to={`/players/${player.id}`} className="drafted-list__player">
          {summary}
        </Link>
      )}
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
      {points !== undefined && (
        <p className="drafted-list__points">
          <strong>{formatNumber(points, 2)}</strong> points
        </p>
      )}
    </li>
  )
}
