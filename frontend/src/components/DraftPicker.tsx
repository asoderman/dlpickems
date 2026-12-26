import { useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { heroIconUrl } from '../heroIcons'
import { ItemBadges } from './ItemBadges'
import { ItemTooltip } from './ItemTooltip'
import { Placeholder } from './Placeholder'
import type { DraftPlayer, Item, RecentMatch, ScoringScheme } from '../types'
import './DraftPicker.css'

/** In-game item category colours used for the selection medallions. */
const MEDALLION_COLORS = ['weapon', 'vitality', 'spirit'] as const
type MedallionColor = (typeof MEDALLION_COLORS)[number]

/**
 * Pick a medallion colour that looks random but is stable for a given
 * offer/player pair, so it doesn't change on re-render.
 */
function medallionColor(offerId: number, playerId: number): MedallionColor {
  let hash = (offerId * 2654435761 + playerId * 40503) >>> 0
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

type DraftPickerProps = {
  offerId: number
  players: DraftPlayer[]
  /** 1-based number of the pick being made. */
  choice: number
  totalChoices: number
  onSelect: (player: DraftPlayer) => void
  onReroll: () => void
  /** Real-world team name for a player, shown in the hover tooltip. */
  playerTeamName?: (player: DraftPlayer) => string | undefined
  /** Scheme whose point values the item tooltips show. */
  scheme?: ScoringScheme | null
  /**
   * Page header drawn in a band above the stage, on the same background.
   * The stage shrinks to keep the whole picker on one screen.
   */
  header?: ReactNode
}

export function DraftPicker({
  offerId,
  players,
  choice,
  totalChoices,
  onSelect,
  onReroll,
  playerTeamName,
  scheme = null,
  header,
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
      <div className="draft-picker__stage">
        <SigilWheel />

        <header className="draft-picker__title">
          <h1>Select Player</h1>
          <p>
            Choice {choice} of {totalChoices}
          </p>
        </header>

        {players.slice(0, SLOT_POSITIONS.length).map((player, index) => (
          <SelectionMedallion
            key={player.id}
            player={player}
            color={medallionColor(offerId, player.id)}
            style={SLOT_POSITIONS[index]}
            tooltipSide={ITEM_TOOLTIP_SIDES[index]}
            teamName={playerTeamName?.(player)}
            scheme={scheme}
            onSelect={onSelect}
          />
        ))}

        <div className="draft-picker__center">
          <button
            type="button"
            className="draft-picker__reroll"
            onClick={onReroll}
          >
            Use Re-Roll
          </button>
        </div>
      </div>
    </section>
  )
}

type SelectionMedallionProps = {
  player: DraftPlayer
  color: MedallionColor
  style: CSSProperties
  tooltipSide: TooltipSide
  teamName: string | undefined
  scheme: ScoringScheme | null
  onSelect: (player: DraftPlayer) => void
}

function SelectionMedallion({
  player,
  color,
  style,
  tooltipSide,
  teamName,
  scheme,
  onSelect,
}: SelectionMedallionProps) {
  // The item under the pointer (or focus) replaces the player tooltip.
  const [hoveredItem, setHoveredItem] = useState<Item | null>(null)
  const nameClass = isHighTier(player)
    ? 'medallion__name medallion__name--high-tier'
    : 'medallion__name'

  return (
    <div className="medallion" data-color={color} style={style}>
      <button
        type="button"
        className="medallion__button"
        onClick={() => onSelect(player)}
      >
        <span className="medallion__ring" aria-hidden="true" />
        <span className="medallion__image">
          <Placeholder text={player.name} className="medallion__placeholder" />
        </span>
        <span className={nameClass}>{player.name}</span>
      </button>
      {hoveredItem !== null ? (
        <div
          className="medallion__item-tooltip"
          data-side={tooltipSide}
          role="tooltip"
        >
          <ItemTooltip item={hoveredItem} scheme={scheme} />
        </div>
      ) : (
        <div className="medallion__tooltip">
          <Link to={`/players/${player.id}`}>
            <strong>{player.name}</strong>
          </Link>
          {player.team_id !== null ? (
            <Link to={`/teams/${player.team_id}`}>
              {teamName ?? 'Unknown Team'}
            </Link>
          ) : (
            <span>Free Agent</span>
          )}
          <span>Price: {player.price}</span>
          {player.items.length === 0 && <span>No items</span>}
          <RecentPerformance
            playerId={player.id}
            matches={player.recent_matches}
          />
        </div>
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
                  <HeroIcon heroId={match.hero_id} name={match.hero} />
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

type HeroIconProps = { heroId: number | null; name: string | null }

/** A hero's portrait, or their name when there is no portrait. */
function HeroIcon({ heroId, name }: HeroIconProps) {
  const url = heroIconUrl(heroId)
  const label = name ?? 'Unknown hero'
  return url !== undefined ? (
    <img
      src={url}
      alt={label}
      className="recent-performance__hero"
      draggable={false}
    />
  ) : (
    label
  )
}

/**
 * Prices map onto item tiers (800 = T1 … 6400 = T4). Like tier 3+ items in
 * game, expensive players get a larger, slightly tilted name.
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
