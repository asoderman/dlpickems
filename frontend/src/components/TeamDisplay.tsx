import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Placeholder } from './Placeholder'
import { PlayerCard } from './PlayerCard'
import type { PlayerSummary } from '../types'

export type TeamDisplayKind = 'team' | 'userteam'

type TeamDisplayProps = {
  id: number
  name: string
  players: PlayerSummary[]
  /** Whether this is a real team or a user-created fantasy team. */
  kind: TeamDisplayKind
  /** Optional per-player content shown as a vertical card extension. */
  playerExtra?: (player: PlayerSummary) => ReactNode
  /**
   * Optional per-player real team name, shown in the card's hover tooltip.
   */
  playerTeamName?: (player: PlayerSummary) => string | undefined
  /** When provided, a reroll control is shown at the top right. */
  reroll?: () => void
  /** Whether the title links to the team page. Set false for non-team
   * containers such as a player pool. */
  linkTitle?: boolean
  /** Whether the title shows a logo placeholder. Set false for containers
   * without a team (e.g. a draft's offering pool). */
  showLogo?: boolean
  /** When provided, each player card becomes clickable for selection
   * (e.g. accepting a draft offer) instead of linking to the player page. */
  onSelect?: (player: PlayerSummary) => void
}

export function TeamDisplay({
  id,
  name,
  players,
  kind,
  playerExtra,
  playerTeamName,
  reroll,
  linkTitle = true,
  showLogo = true,
  onSelect,
}: TeamDisplayProps) {
  const href = kind === 'team' ? `/teams/${id}` : `/user-teams/${id}`

  const title = (
    <>
      {showLogo && <Placeholder text={name} width={48} height={48} />}
      <h2>{name}</h2>
    </>
  )

  return (
    <section className="team-display">
      <header className="team-display__header">
        {linkTitle ? (
          <Link to={href} className="team-display__title">
            {title}
          </Link>
        ) : (
          <div className="team-display__title">{title}</div>
        )}
        {reroll !== undefined && (
          <button type="button" className="team-display__reroll" onClick={reroll}>
            Reroll (does nothing)
          </button>
        )}
      </header>
      <ul className="team-display__players">
        {players.map((player) => (
          <li key={player.id}>
            <PlayerCard
              player={player}
              extra={playerExtra?.(player)}
              teamName={playerTeamName?.(player)}
              onSelect={onSelect}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}