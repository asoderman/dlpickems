import { useState } from 'react'
import { Link } from 'react-router-dom'
import { MAX_TEAM_SIZE } from '../constants'
import type { DraftedPlayer, Item, ScoringScheme } from '../types'
import { ItemBadges } from './ItemBadges'
import { ItemIcon } from './ItemIcon'
import { ItemTooltip } from './ItemTooltip'
import { PlayerAvatar } from './PlayerAvatar'
import { PlayerTooltip } from './PlayerTooltip'
import './DraftedPlayers.css'

/** Remembers the "Show Items" choice between visits. */
const SHOW_ITEMS_KEY = 'draftedPlayers.showItems'

/** Shown unless turned off, or unless the browser blocks storage. */
function loadShowItems(): boolean {
  try {
    return localStorage.getItem(SHOW_ITEMS_KEY) !== 'false'
  } catch {
    return false
  }
}

function saveShowItems(showItems: boolean) {
  try {
    localStorage.setItem(SHOW_ITEMS_KEY, String(showItems))
  } catch {
    // Storage is blocked: the choice lasts until the page is left.
  }
}

type DraftedPlayersProps = {
  /** Name of the user's team, shown above the slots. */
  name: string
  /** In the order they were drafted. */
  players: DraftedPlayer[]
  /** Real-world team name for a player, shown in their tooltip. */
  teamName: (player: DraftedPlayer) => string | undefined
  /** Scheme whose point values the item tooltips show. */
  scheme: ScoringScheme | null
}

/**
 * The user's drafted players, laid out like the in-game inventory
 * (citadel_mods_purchased_panel): two rows of slots, empty until filled.
 */
export function DraftedPlayers({
  name,
  players,
  teamName,
  scheme,
}: DraftedPlayersProps) {
  const [showItems, setShowItems] = useState(loadShowItems)
  const emptySlots = Math.max(0, MAX_TEAM_SIZE - players.length)
  return (
    <section className="drafted-players" aria-label="Drafted players">
      <h2 className="drafted-players__name">{name}</h2>
      <label className="drafted-players__toggle">
        <input
          type="checkbox"
          checked={showItems}
          onChange={(event) => {
            setShowItems(event.target.checked)
            saveShowItems(event.target.checked)
          }}
        />
        Show Items
      </label>
      <ul className="drafted-players__slots">
        {players.map((player) => (
          <DraftedPlayerSlot
            key={player.id}
            player={player}
            teamName={teamName(player)}
            scheme={scheme}
            showItems={showItems}
          />
        ))}
        {Array.from({ length: emptySlots }, (_, index) => (
          <li
            key={`empty-${index}`}
            className="drafted-players__slot"
            aria-hidden="true"
          />
        ))}
      </ul>
    </section>
  )
}

type DraftedPlayerSlotProps = {
  player: DraftedPlayer
  teamName: string | undefined
  scheme: ScoringScheme | null
  /** Whether the player's items are drawn over their picture. */
  showItems: boolean
}

function DraftedPlayerSlot({
  player,
  teamName,
  scheme,
  showItems,
}: DraftedPlayerSlotProps) {
  const [hoveredItem, setHoveredItem] = useState<Item | null>(null)
  return (
    <li className="drafted-players__slot drafted-players__slot--filled">
      <Link
        to={`/players/${player.id}`}
        className="drafted-players__link"
        aria-label={player.name}
      >
        <PlayerAvatar player={player} className="drafted-players__avatar" />
        {/* The tooltip has the same items with names, for screen readers. */}
        {showItems && (
          <span className="drafted-players__overlay" aria-hidden="true">
            {player.items.map((item) => (
              <ItemIcon key={item.id} item={item} />
            ))}
          </span>
        )}
      </Link>
      <PlayerTooltip
        player={player}
        teamName={teamName}
        className="drafted-players__tooltip"
      >
        <ItemBadges
          items={player.items}
          className="drafted-players__items"
          onHover={setHoveredItem}
        />
        {hoveredItem !== null && (
          <div className="drafted-players__item-tooltip" role="tooltip">
            <ItemTooltip item={hoveredItem} scheme={scheme} />
          </div>
        )}
      </PlayerTooltip>
    </li>
  )
}
