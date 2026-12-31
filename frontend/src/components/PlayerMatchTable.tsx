import { Link } from 'react-router-dom'
import { formatDate, formatNumber } from '../format'
import type { PlayerMatch } from '../types'
import { HeroIcon } from './HeroIcon'
import { ResultBadge } from './ResultBadge'
import { TeamLogo } from './TeamLogo'
import { StatsTable, type StatsColumn } from './StatsTable'

const COLUMNS: StatsColumn<PlayerMatch>[] = [
  {
    header: 'Date',
    render: (match) => (
      <Link to={`/matches/${match.match_id}`} className="stats-table__row-link">
        {formatDate(match.date_played)}
      </Link>
    ),
  },
  {
    header: 'Hero',
    render: (match) => (
      <HeroIcon heroId={match.hero_id} name={match.hero} className="hero-icon" />
    ),
  },
  {
    header: 'Opponent',
    render: (match) => (
      <>
        <TeamLogo url={match.opponent?.logo_url} />
        {match.opponent?.name ?? 'Unknown'}
      </>
    ),
  },
  { header: 'Result', render: (match) => <ResultBadge won={match.won} /> },
  {
    header: 'K / D / A',
    numeric: true,
    render: (match) => `${match.kills} / ${match.deaths} / ${match.assists}`,
  },
  {
    header: 'Damage',
    numeric: true,
    render: (match) => formatNumber(match.player_damage),
  },
  { header: 'Healing', numeric: true, render: (match) => formatNumber(match.healing) },
  { header: 'Souls', numeric: true, render: (match) => formatNumber(match.net_worth) },
]

const STAND_IN: StatsColumn<PlayerMatch> = {
  header: 'Played by',
  render: (match) => match.stand_in?.name ?? '',
}

/** A player's matches, each row linking to the match. */
export function PlayerMatchTable({ matches }: { matches: PlayerMatch[] }) {
  if (matches.length === 0) {
    return <p>No matches yet.</p>
  }
  return (
    <StatsTable
      caption="Matches"
      columns={
        matches.some((match) => match.stand_in !== null)
          ? [...COLUMNS, STAND_IN]
          : COLUMNS
      }
      rows={matches}
      rowKey={(match) => match.match_id}
    />
  )
}
