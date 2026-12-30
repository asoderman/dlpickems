import { useState } from 'react'
import { Link } from 'react-router-dom'
import { MAX_TEAM_SIZE } from '../constants'
import type { DraftedPlayer, Item, ScoringScheme, TeamWithRegion } from '../types'
import { ItemBadges } from './ItemBadges'
import { ItemIcon } from './ItemIcon'
import { ItemTooltip } from './ItemTooltip'
import { PlayerAvatar } from './PlayerAvatar'
import { PlayerTooltip } from './PlayerTooltip'
import { Souls } from './Souls'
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
  /** Real-world team of a player, shown in their tooltip. */
  playerTeam: (player: DraftedPlayer) => TeamWithRegion | undefined
  /** Scheme whose point values the item tooltips show. */
  scheme: ScoringScheme | null
  /** Sells a player; without it the team can't be changed. */
  onSell?: (player: DraftedPlayer) => void
}

/** What selling gives back: half the price. */
function refund(player: DraftedPlayer): number {
  return Math.floor((player.price ?? 0) / 2)
}

/**
 * The user's drafted players, laid out like the in-game inventory
 * (citadel_mods_purchased_panel): two rows of slots, empty until filled.
 */
export function DraftedPlayers({
  name,
  players,
  playerTeam,
  scheme,
  onSell,
}: DraftedPlayersProps) {
  const [showItems, setShowItems] = useState(loadShowItems)
  // What the players on the team cost, items included.
  const netWorth = players.reduce((sum, player) => sum + (player.price ?? 0), 0)
  const emptySlots = Math.max(0, MAX_TEAM_SIZE - players.length)
  return (
    <section className="drafted-players" aria-label="Drafted players">
      <header className="drafted-players__header">
        <h2 className="drafted-players__name">{name}</h2>
        <p className="drafted-players__worth">
          Net Worth <Souls amount={netWorth} />
        </p>
      </header>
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
            key={player.slot_id}
            player={player}
            team={playerTeam(player)}
            scheme={scheme}
            showItems={showItems}
            onSell={onSell}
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
      {onSell !== undefined && players.length > 0 && (
        <p className="drafted-players__hint">Click a player to sell for half price</p>
      )}
    </section>
  )
}

type DraftedPlayerSlotProps = {
  player: DraftedPlayer
  team: TeamWithRegion | undefined
  scheme: ScoringScheme | null
  /** Whether the player's items are drawn over their picture. */
  showItems: boolean
  onSell: ((player: DraftedPlayer) => void) | undefined
}

function DraftedPlayerSlot({
  player,
  team,
  scheme,
  showItems,
  onSell,
}: DraftedPlayerSlotProps) {
  const [hoveredItem, setHoveredItem] = useState<Item | null>(null)
  const picture = (
    <>
      <PlayerAvatar player={player} className="drafted-players__avatar" />
      {/* The tooltip has the same items with names, for screen readers. */}
      {showItems && (
        <span className="drafted-players__overlay" aria-hidden="true">
          {player.items.map((item) => (
            <ItemIcon key={item.id} item={item} />
          ))}
        </span>
      )}
    </>
  )
  return (
    <li className="drafted-players__slot drafted-players__slot--filled">
      {onSell !== undefined ? (
        <button
          type="button"
          className="drafted-players__link drafted-players__sell"
          aria-label={`Sell ${player.name} for ${refund(player)} souls`}
          onClick={() => onSell(player)}
        >
          {picture}
          <span className="drafted-players__refund" aria-hidden="true">
            Sell
            <Souls amount={refund(player)} />
          </span>
        </button>
      ) : player.id !== null ? (
        <Link
          to={`/players/${player.id}`}
          className="drafted-players__link"
          aria-label={player.name}
        >
          {picture}
        </Link>
      ) : (
        <div className="drafted-players__link">{picture}</div>
      )}
      <PlayerTooltip
        player={player}
        team={team}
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
