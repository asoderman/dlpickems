import { Link } from 'react-router-dom'
import { formatDateTime, formatDuration } from '../format'
import { wonBy } from '../record'
import type { MatchSummary } from '../types'
import { ResultBadge } from './ResultBadge'
import { TeamLogo } from './TeamLogo'

type MatchListProps = {
  matches: MatchSummary[]
  /** Shows each match as a win or loss for this team. */
  teamId?: number
}

/** Matches as rows linking to their pages. */
export function MatchList({ matches, teamId }: MatchListProps) {
  return (
    <ul className="match-list">
      {matches.map((match) => (
        <li key={match.id}>
          <Link to={`/matches/${match.id}`} className="match-list__row">
            <span className="match-list__teams">
              <TeamName
                name={match.team1_name}
                logoUrl={match.team1_logo_url}
                won={match.winner === 1}
              />
              <span className="match-list__vs">vs</span>
              <TeamName
                name={match.team2_name}
                logoUrl={match.team2_logo_url}
                won={match.winner === 2}
              />
            </span>
            {teamId !== undefined && <ResultBadge won={wonBy(match, teamId)} />}
            <span className="match-list__meta">
              {formatDateTime(match.date_played)}
              {match.duration_s !== null && ` · ${formatDuration(match.duration_s)}`}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

type TeamNameProps = { name: string; logoUrl: string | null; won: boolean }

function TeamName({ name, logoUrl, won }: TeamNameProps) {
  return (
    <span className="match-list__team" data-won={won}>
      <TeamLogo url={logoUrl} />
      {name}
      {won && <span className="visually-hidden"> (won)</span>}
    </span>
  )
}
