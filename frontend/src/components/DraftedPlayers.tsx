import { useEffect, useRef, useState, type MouseEvent, type PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { MAX_TEAM_SIZE } from '../constants'
import { keepOnScreen } from '../keepOnScreen'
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

/**
 * Selling by touch takes two taps: the first shows what a sale gives back, as
 * hovering does for a mouse. Some browsers send no click for a tap that reveals
 * something, so taps are counted by their pointerdown.
 */
function useTapTwice(action: () => void) {
  const [armed, setArmed] = useState(false)
  // Set by a press on this button, so a stray click never sells.
  const ready = useRef(false)
  const button = useRef<HTMLButtonElement>(null)

  // Touching anything else takes the first tap back.
  useEffect(() => {
    if (!armed) {
      return
    }
    function disarm(event: Event) {
      if (!button.current?.contains(event.target as Node)) {
        setArmed(false)
      }
    }
    document.addEventListener('pointerdown', disarm)
    return () => document.removeEventListener('pointerdown', disarm)
  }, [armed])

  return {
    ref: button,
    'data-armed': armed,
    onPointerDown: (event: PointerEvent) => {
      const touch = event.pointerType === 'touch'
      ready.current = !touch || armed
      setArmed(touch)
    },
    // The touch became a scroll.
    onPointerCancel: () => setArmed(false),
    onClick: (event: MouseEvent) => {
      // A click from the keyboard has no detail.
      if (event.detail === 0 || ready.current) {
        action()
      }
      ready.current = false
    },
  }
}

/** Above or below all slots, so that it covers none of them. */
function placeTooltip(tooltip: HTMLElement | null) {
  keepOnScreen(tooltip, tooltip?.closest('.drafted-players__slots'))
}

/** On top of the player's tooltip, or as near as fits. */
function placeItemTooltip(tooltip: HTMLElement | null) {
  keepOnScreen(tooltip)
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
  const sellButton = useTapTwice(() => onSell?.(player))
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
    <li
      className="drafted-players__slot drafted-players__slot--filled"
      // A tap counts as entering, too.
      onMouseEnter={(event) =>
        placeTooltip(
          event.currentTarget.querySelector<HTMLElement>('.drafted-players__tooltip'),
        )
      }
    >
      {onSell !== undefined ? (
        <button
          type="button"
          className="drafted-players__link drafted-players__sell"
          aria-label={`Sell ${player.name} for ${refund(player)} souls`}
          {...sellButton}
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
          <div
            key={hoveredItem.id}
            ref={placeItemTooltip}
            className="drafted-players__item-tooltip"
            role="tooltip"
          >
            <ItemTooltip item={hoveredItem} scheme={scheme} />
          </div>
        )}
      </PlayerTooltip>
    </li>
  )
}
