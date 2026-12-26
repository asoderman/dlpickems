import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { DraftedPlayer } from '../types'
import './PlayerTooltip.css'

type PlayerTooltipProps = {
  player: DraftedPlayer
  /** Real-world team name; only used when the player has a team. */
  teamName: string | undefined
  /** Positions the tooltip and decides when it is visible. */
  className: string
  /** Shown below the player's name, team and price. */
  children: ReactNode
}

/** A player's name, team and price, with room for more below. */
export function PlayerTooltip({
  player,
  teamName,
  className,
  children,
}: PlayerTooltipProps) {
  return (
    <div className={`player-tooltip ${className}`}>
      <Link to={`/players/${player.id}`}>
        <strong>{player.name}</strong>
      </Link>
      {player.team_id !== null ? (
        <Link to={`/teams/${player.team_id}`}>{teamName ?? 'Unknown Team'}</Link>
      ) : (
        <span>Free Agent</span>
      )}
      {player.price !== null && <span>Price: {player.price}</span>}
      {player.items.length === 0 && <span>No items</span>}
      {children}
    </div>
  )
}
