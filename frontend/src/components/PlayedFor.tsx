import { Link } from 'react-router-dom'
import { formatPeriod } from '../format'
import type { PlayerSummary, StandIn } from '../types'
import { PlayerAvatar } from './PlayerAvatar'

type PlayedForProps = {
  player: PlayerSummary
  since: string | null
  until: string | null
  /** Said below their name, e.g. whom they replace. */
  note?: string
}

/** Someone who played for a team without being on its roster now. */
function PlayedForCard({ player, since, until, note }: PlayedForProps) {
  return (
    <Link to={`/players/${player.id}`} className="card">
      <PlayerAvatar player={player} className="avatar" />
      <span className="card__text">
        <strong>{player.name}</strong>
        {note !== undefined && <small>{note}</small>}
        <small>{formatPeriod(since, until)}</small>
      </span>
    </Link>
  )
}

export function PastPlayers({ rows }: { rows: Omit<PlayedForProps, 'note'>[] }) {
  if (rows.length === 0) {
    return null
  }
  return (
    <section>
      <h2>Past players</h2>
      <ul className="card-grid">
        {rows.map((row) => (
          <li key={`${row.player.id}-${row.until}`}>
            <PlayedForCard {...row} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Entries where nobody stands in are left out; the roster shows who is out. */
export function StandInList({ entries }: { entries: StandIn[] }) {
  const rows = entries.flatMap((entry) =>
    entry.player === null ? [] : [{ ...entry, player: entry.player }],
  )
  if (rows.length === 0) {
    return null
  }
  return (
    <section>
      <h2>Stand-ins</h2>
      <ul className="card-grid">
        {rows.map((entry) => (
          <li key={entry.id}>
            <PlayedForCard
              player={entry.player}
              since={entry.starts_at}
              until={entry.ends_at}
              note={entry.absent === null ? undefined : `For ${entry.absent.name}`}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}
