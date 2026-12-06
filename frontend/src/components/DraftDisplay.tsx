import type { ReactNode } from 'react'
import { TeamDisplay } from './TeamDisplay'
import type { TeamDisplayKind } from './TeamDisplay'
import type { PlayerSummary } from '../types'

type DraftDisplayProps = {
  id: number
  name: string
  players: PlayerSummary[]
  kind?: TeamDisplayKind
  /** Optional per-player content shown as a vertical card extension. */
  playerExtra?: (player: PlayerSummary) => ReactNode
  /**
   * Optional per-player real team name, shown in the card's hover tooltip.
   */
  playerTeamName?: (player: PlayerSummary) => string | undefined
  /** Whether the title links to the team page. Set false for non-team
   * containers such as a Draft Display */
  linkTitle?: boolean
  /** Whether the title shows a logo placeholder. Set false for containers
   * without a team (e.g. a draft's offering pool). */
  showLogo?: boolean
  /** When provided, each player card becomes clickable for selection. */
  onSelect?: (player: PlayerSummary) => void
}

const noop = () => {}

export function DraftDisplay({
  id,
  name,
  players,
  kind = 'team',
  playerExtra,
  playerTeamName,
  linkTitle = true,
  showLogo = true,
  onSelect,
}: DraftDisplayProps) {
  return (
    <div className="draft-display">
      <TeamDisplay
        id={id}
        name={name}
        players={players.slice(0, 6)}
        kind={kind}
        playerExtra={playerExtra}
        playerTeamName={playerTeamName}
        reroll={noop}
        linkTitle={linkTitle}
        showLogo={showLogo}
        onSelect={onSelect}
      />
    </div>
  )
}
