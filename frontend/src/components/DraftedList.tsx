import { Link } from 'react-router-dom'
import { formatChange, formatNumber } from '../format'
import { isShownStat, statLabel, summarizeEffect } from '../itemEffects'
import type { DraftedPlayer, Item, ItemPoints, PlayerBreakdown } from '../types'
import { ItemIcon } from './ItemIcon'
import { PlayerAvatar } from './PlayerAvatar'
import { Souls } from './Souls'
import './DraftedList.css'

type DraftedListProps = {
  players: DraftedPlayer[]
  /** Name of a player's real-world team. */
  teamName: (player: DraftedPlayer) => string | undefined
  /** How a player scored; undefined until then. */
  scoreOf?: (player: DraftedPlayer) => PlayerBreakdown | undefined
  /** The day the scored week starts on, to link to its matches. */
  week?: string | null
  /** Whether all results are in; until then, players may still play. */
  final?: boolean
}

/** The players of a team with their items and, once scored, their points. */
export function DraftedList({
  players,
  teamName,
  scoreOf,
  week = null,
  final = false,
}: DraftedListProps) {
  return (
    <ul className="drafted-list">
      {players.map((player) => (
        <DraftedRow
          key={player.slot_id}
          player={player}
          teamName={teamName(player)}
          score={scoreOf?.(player)}
          week={week}
          final={final}
        />
      ))}
    </ul>
  )
}

type DraftedRowProps = {
  player: DraftedPlayer
  teamName: string | undefined
  score: PlayerBreakdown | undefined
  week: string | null
  final: boolean
}

function DraftedRow({ player, teamName, score, week, final }: DraftedRowProps) {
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
      <DraftedItems items={player.items} scored={score?.item_points} />
      {score !== undefined && (
        <>
          <p className="drafted-list__points">
            <strong>{formatNumber(score.total, 2)}</strong> points
            {score.games !== undefined && score.games > 0 && (
              <small>
                <GamesPlayed games={score.games} playerId={player.id} week={week} />
              </small>
            )}
          </p>
          {score.stand_ins?.map((standIn) => (
            <p key={standIn.id} className="drafted-list__stand-in">
              Points from <Link to={`/players/${standIn.id}`}>{standIn.name}</Link>, who
              stood in for {standIn.games} {standIn.games === 1 ? 'game' : 'games'}
            </p>
          ))}
          <PlayerStats score={score} items={player.items} final={final} />
        </>
      )}
    </li>
  )
}

type GamesPlayedProps = { games: number; playerId: number | null; week: string | null }

/** How many games the points are from, linking to them. */
function GamesPlayed({ games, playerId, week }: GamesPlayedProps) {
  const label = `${games} ${games === 1 ? 'game' : 'games'} played`
  if (playerId === null || week === null) {
    return label
  }
  return <Link to={`/players/${playerId}/weeks/${week}`}>{label}</Link>
}

type DraftedItemsProps = {
  items: Item[]
  /** What each item did, as it was when the week was scored. */
  scored: ItemPoints[] | undefined
}

function DraftedItems({ items, scored }: DraftedItemsProps) {
  const shown = scored ?? items.map((item) => ({ ...item, item_id: item.id, points: null }))
  if (shown.length === 0) {
    return <p className="drafted-list__items">No items</p>
  }
  return (
    <ul className="drafted-list__items">
      {shown.map((item) => {
        // Gone if an admin deleted it since.
        const effects = items.find((row) => row.id === item.item_id)?.effects
        return (
          <li key={item.item_id}>
            <ItemIcon item={item} />
            <span className="card__text">
              <strong>{item.name}</strong>
              {item.points !== null && (
                <span className="item-change" data-sign={Math.sign(item.points)}>
                  {formatChange(item.points, 2)} points
                </span>
              )}
              {effects !== undefined && (
                <small>
                  {effects.map(summarizeEffect).join('; ') || 'No effect on scoring'}
                </small>
              )}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

type PlayerStatsProps = {
  score: PlayerBreakdown
  items: Item[]
  final: boolean
}

/** The stats with the points they gave, items included. */
function PlayerStats({ score, items, final }: PlayerStatsProps) {
  // Also when they gave nothing, or it looks as if the item doesn't work.
  const ofItems = new Set(
    items.flatMap((item) => item.effects.map((effect) => effect.stat)),
  )
  const stats = Object.entries(score.stats)
  if (stats.every(([, value]) => value === 0)) {
    return (
      <p className="drafted-list__stats">{final ? "Didn't play" : 'No results yet'}</p>
    )
  }
  return (
    <dl className="drafted-list__stats">
      {stats
        .filter(
          ([stat]) => ofItems.has(stat) || isShownStat(stat, score.points[stat] ?? 0),
        )
        .map(([stat, value]) => (
        <div key={stat}>
          <dt>{statLabel(stat)}</dt>
          <dd>
            {formatNumber(value)}
            <small>{formatChange(score.points[stat] ?? 0, 2)}</small>
          </dd>
        </div>
      ))}
    </dl>
  )
}
