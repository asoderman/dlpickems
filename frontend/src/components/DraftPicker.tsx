import { useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { HeroIcon } from './HeroIcon'
import { ItemBadges } from './ItemBadges'
import { ItemTooltip } from './ItemTooltip'
import { PlayerAvatar } from './PlayerAvatar'
import { PlayerTooltip } from './PlayerTooltip'
import { Souls } from './Souls'
import { keepOnScreen } from '../keepOnScreen'
import type { DraftPlayer, Item, RecentMatch, ScoringScheme, TeamWithRegion } from '../types'
import './DraftPicker.css'

/** In-game item category colours used for the selection medallions. */
const MEDALLION_COLORS = ['weapon', 'vitality', 'spirit'] as const
type MedallionColor = (typeof MEDALLION_COLORS)[number]

/**
 * Pick a medallion colour that looks random but is stable for a given
 * offer and position, so it doesn't change on re-render.
 */
function medallionColor(offerId: number, choice: number): MedallionColor {
  let hash = (offerId * 2654435761 + choice * 40503) >>> 0
  hash ^= hash >>> 15
  hash = Math.imul(hash, 2246822519) >>> 0
  hash ^= hash >>> 13
  return MEDALLION_COLORS[hash % MEDALLION_COLORS.length]
}

/**
 * Slot positions (left-low, centre-high, right-low), in % of the stage.
 * Each sits on one of the inner sigil's circles: 492px from the wheel
 * centre (960, 920) at -60°, 0° and +60°, in 1920x1080 Panorama space.
 */
const SLOT_POSITIONS: CSSProperties[] = [
  { left: '27.81%', top: '62.41%' },
  { left: '50%', top: '39.63%' },
  { left: '72.19%', top: '62.41%' },
]

/**
 * Which side of each slot's medallion the item tooltip opens on, keeping it
 * on screen: the right-hand slot opens to the left.
 */
const ITEM_TOOLTIP_SIDES = ['right', 'right', 'left'] as const
type TooltipSide = (typeof ITEM_TOOLTIP_SIDES)[number]

/** What is leaving the screen: the picked player, or every player for a re-roll. */
export type Leaving = { offerId: number; picked: number | null }

type DraftPickerProps = {
  offerId: number
  players: DraftPlayer[]
  /** 1-based number of the pick being made. */
  choice: number
  totalChoices: number
  /** What the user has left; more expensive players can't be selected. */
  souls: number
  leaving: Leaving | null
  onSelect: (player: DraftPlayer) => void
  /** The button in the middle. */
  center: ReactNode
  /** Real-world team of a player, shown in the hover tooltip. */
  playerTeam?: (player: DraftPlayer) => TeamWithRegion | undefined
  /** Scheme whose point values the item tooltips show. */
  scheme?: ScoringScheme | null
  /**
   * Page header drawn in a band above the stage, on the same background.
   * The stage shrinks to keep the whole picker on one screen.
   */
  header?: ReactNode
  /** Drawn in the top right corner of the stage, or above it on small screens. */
  aside?: ReactNode
  /** Drawn at the bottom centre of the stage, or below it on small screens. */
  inventory?: ReactNode
}

export function DraftPicker({
  offerId,
  players,
  choice,
  totalChoices,
  souls,
  leaving,
  onSelect,
  center,
  playerTeam,
  scheme = null,
  header,
  aside,
  inventory,
}: DraftPickerProps) {
  return (
    <section
      className={['draft-picker', header !== undefined && 'draft-picker--with-header']
        .filter(Boolean)
        .join(' ')}
      aria-label="Player draft"
    >
      <div className="draft-picker__bg" aria-hidden="true" />
      {header !== undefined && <div className="draft-picker__header">{header}</div>}
      <div className="draft-picker__board">
        <header className="draft-picker__title">
          <h1>Select Player</h1>
          <p>
            Choice {choice} of {totalChoices}
          </p>
          <div className="draft-picker__souls" data-testid="souls">
            <Souls amount={souls} />
          </div>
        </header>

        {aside !== undefined && <div className="draft-picker__aside">{aside}</div>}

        <div className="draft-picker__stage">
          <SigilWheel />
          {players.slice(0, SLOT_POSITIONS.length).map((player, index) => (
            <SelectionMedallion
              // A new offer mounts new medallions, which plays their reveal.
              key={`${offerId}-${player.choice}`}
              player={player}
              index={index}
              color={medallionColor(offerId, player.choice)}
              tooltipSide={ITEM_TOOLTIP_SIDES[index]}
              team={playerTeam?.(player)}
              scheme={scheme}
              affordable={player.price <= souls}
              state={
                leaving?.offerId !== offerId
                  ? 'offered'
                  : leaving.picked === player.choice
                    ? 'picked'
                    : 'dismissed'
              }
              onSelect={onSelect}
            />
          ))}
        </div>

        <div className="draft-picker__center">{center}</div>

        {inventory !== undefined && (
          <div className="draft-picker__inventory">{inventory}</div>
        )}
      </div>
    </section>
  )
}

/** For a tooltip in a medallion, which it opens above or below. */
function placeTooltip(tooltip: HTMLElement | null) {
  keepOnScreen(tooltip, tooltip?.parentElement)
}

type SelectionMedallionProps = {
  player: DraftPlayer
  /** Position on the stage, clockwise from the left. */
  index: number
  color: MedallionColor
  tooltipSide: TooltipSide
  team: TeamWithRegion | undefined
  scheme: ScoringScheme | null
  affordable: boolean
  state: 'offered' | 'picked' | 'dismissed'
  onSelect: (player: DraftPlayer) => void
}

function SelectionMedallion({
  player,
  index,
  color,
  tooltipSide,
  team,
  scheme,
  affordable,
  state,
  onSelect,
}: SelectionMedallionProps) {
  // The item under the pointer (or focus) replaces the player tooltip.
  const [hoveredItem, setHoveredItem] = useState<Item | null>(null)
  const nameClass = [
    'medallion__name',
    player.id === null
      ? 'medallion__name--long'
      : isHighTier(player) && 'medallion__name--high-tier',
  ]
    .filter(Boolean)
    .join(' ')

  return (
    <div
      className="medallion"
      data-color={color}
      data-state={state}
      data-high-tier={isHighTier(player)}
      data-affordable={affordable}
      style={{ ...SLOT_POSITIONS[index], '--index': index } as CSSProperties}
      // A tap counts as entering, too.
      onMouseEnter={(event) =>
        placeTooltip(event.currentTarget.querySelector<HTMLElement>('.medallion__tooltip'))
      }
    >
      <button
        type="button"
        className="medallion__button"
        // Not `disabled`, so that keyboard users still get the tooltip.
        aria-disabled={!affordable || state !== 'offered'}
        onClick={() => affordable && state === 'offered' && onSelect(player)}
      >
        <span className="medallion__ring" aria-hidden="true" />
        <span className="medallion__price">
          <Souls amount={player.price} />
        </span>
        <span className="medallion__image">
          <PlayerAvatar player={player} className="medallion__avatar" />
        </span>
        <span className={nameClass}>{player.name}</span>
        {!affordable && <span className="visually-hidden">Not enough souls</span>}
      </button>
      {hoveredItem !== null ? (
        <div
          key={hoveredItem.id}
          ref={placeTooltip}
          className="medallion__item-tooltip"
          data-side={tooltipSide}
          role="tooltip"
        >
          <ItemTooltip item={hoveredItem} scheme={scheme} />
        </div>
      ) : (
        <PlayerTooltip
          ref={placeTooltip}
          player={player}
          team={team}
          className="medallion__tooltip"
          priceParts={player.price_parts}
          affordable={affordable}
        >
          {player.id !== null && (
            <RecentPerformance playerId={player.id} matches={player.recent_matches} />
          )}
        </PlayerTooltip>
      )}
      {/* After the tooltip, so Tab reaches its links before an item replaces it. */}
      <ItemBadges
        items={player.items}
        className="medallion__items"
        onHover={setHoveredItem}
      />
    </div>
  )
}

type RecentPerformanceProps = { playerId: number; matches: RecentMatch[] }

/** The player's latest matches: date, hero and kills / deaths / assists. */
function RecentPerformance({ playerId, matches }: RecentPerformanceProps) {
  return (
    <div className="recent-performance">
      <Link
        to={`/players/${playerId}/matches`}
        className="recent-performance__title"
      >
        Recent Performance
      </Link>
      {matches.length === 0 ? (
        <span>No recent matches</span>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Hero</th>
              <th scope="col">K / D / A</th>
            </tr>
          </thead>
          <tbody>
            {matches.map((match) => (
              <tr key={match.match_id}>
                <td>
                  {/* Stretched over the whole row by the stylesheet. */}
                  <Link
                    to={`/matches/${match.match_id}`}
                    className="recent-performance__match"
                  >
                    {new Date(match.date_played).toLocaleDateString(undefined, {
                      month: 'short',
                      day: 'numeric',
                      year: 'numeric',
                    })}
                  </Link>
                </td>
                <td>
                  <HeroIcon
                    heroId={match.hero_id}
                    name={match.hero}
                    className="recent-performance__hero"
                  />
                </td>
                <td>
                  {match.kills} / {match.deaths} / {match.assists}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

/**
 * Like tier 3+ items in game (3200 souls and up), expensive players get a larger,
 * slightly tilted name and a fancier reveal.
 */
function isHighTier(player: DraftPlayer): boolean {
  return player.price >= 3200
}

/**
 * The rotating Street Brawl sigil wheel behind the medallions, layered from
 * the game's brawl_sigil_* textures as in citadel_item_draft_panel.
 */
function SigilWheel() {
  return (
    <div className="sigil-wheel" aria-hidden="true">
      <div className="sigil-wheel__layer sigil-wheel__layer--center" />
      <div className="sigil-wheel__layer sigil-wheel__layer--inner-blur" />
      <div className="sigil-wheel__layer sigil-wheel__layer--inner" />
      <div className="sigil-wheel__layer sigil-wheel__layer--outer" />
    </div>
  )
}
