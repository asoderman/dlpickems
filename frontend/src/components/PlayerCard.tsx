import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PlayerAvatar } from './PlayerAvatar'
import type { PlayerSummary } from '../types'

type PlayerCardProps = {
  player: PlayerSummary
  /**
   * Context-dependent content rendered as a vertical extension below the card
   * (e.g. draft price or modifiers).
   */
  extra?: ReactNode
  /**
   * The player's real team name; when provided, a tooltip with the player name
   * and team name appears when hovering the picture.
   */
  teamName?: string
  /**
   * When provided, the whole card is clickable and calls this instead of
   * navigating. Used for draft selection.
   */
  onSelect?: (player: PlayerSummary) => void
}

export function PlayerCard({ player, extra, teamName, onSelect }: PlayerCardProps) {
  const body = (
    <>
      <span className="player-card__image">
        <PlayerAvatar player={player} className="avatar" />
        {teamName !== undefined && (
          <span className="player-card__tooltip">
            <span>{player.name}</span>
            <span>{teamName}</span>
          </span>
        )}
      </span>
      <span>{player.name}</span>
    </>
  )

  return (
    <div className="player-card">
      {onSelect !== undefined ? (
        <button
          type="button"
          className="player-card__link player-card__select"
          onClick={() => onSelect(player)}
        >
          {body}
        </button>
      ) : (
        <Link to={`/players/${player.id}`} className="player-card__link">
          {body}
        </Link>
      )}
      {/* Outside the link, so buttons in here don't also open the player. */}
      {extra !== undefined && <div className="player-card__extra">{extra}</div>}
    </div>
  )
}