import { Link, useParams } from 'react-router-dom'
import { HeroIcon } from '../components/HeroIcon'
import { ResultBadge } from '../components/ResultBadge'
import { SitePage } from '../components/SitePage'
import { StatsTable, type StatsColumn } from '../components/StatsTable'
import { TeamLogo } from '../components/TeamLogo'
import { formatDateTime, formatDuration, formatNumber } from '../format'
import { useFetch } from '../hooks/useFetch'
import type { Match, MatchParticipant } from '../types'

const COLUMNS: StatsColumn<MatchParticipant>[] = [
  {
    header: 'Hero',
    render: (row) => (
      <HeroIcon heroId={row.hero_id} name={row.hero} className="hero-icon" />
    ),
  },
  {
    header: 'Player',
    render: (row) =>
      row.player_id !== null ? (
        <Link to={`/players/${row.player_id}`}>{row.player_name}</Link>
      ) : (
        'Unknown player'
      ),
  },
  {
    header: 'K / D / A',
    numeric: true,
    render: (row) => `${row.kills} / ${row.deaths} / ${row.assists}`,
  },
  { header: 'Damage', numeric: true, render: (row) => formatNumber(row.player_damage) },
  { header: 'Healing', numeric: true, render: (row) => formatNumber(row.healing) },
  { header: 'Souls', numeric: true, render: (row) => formatNumber(row.net_worth) },
]

export function MatchPage() {
  const { id } = useParams()
  const { data: match, error } = useFetch<Match>(`/matches/${id}`)

  if (match === null) {
    return (
      <SitePage error={error} loading>
        {null}
      </SitePage>
    )
  }

  // Participants on side 0 played for team 1, and side 1 for team 2.
  const teams = [
    { id: match.team1_id, name: match.team1_name, logoUrl: match.team1_logo_url },
    { id: match.team2_id, name: match.team2_name, logoUrl: match.team2_logo_url },
  ]
  const details = [
    match.tournament_name,
    formatDateTime(match.date_played),
    match.duration_s !== null ? formatDuration(match.duration_s) : null,
  ].filter((detail) => detail !== null)

  return (
    <SitePage>
      <h1>
        <TeamLogo url={match.team1_logo_url} />
        {match.team1_name} <span className="match-list__vs">vs</span>{' '}
        <TeamLogo url={match.team2_logo_url} />
        {match.team2_name}
      </h1>
      <p className="site-page__subtitle">
        {details.join(' · ')}
        {match.valve_match_id !== null && (
          <>
            {' · '}
            <a
              href={`https://statlocker.gg/match/${match.valve_match_id}`}
              target="_blank"
              rel="noreferrer"
            >
              View on Statlocker <span aria-hidden="true">{'\u2197\uFE0E'}</span>
            </a>
          </>
        )}
      </p>
      {teams.map((team, side) => {
        const rows = match.participants
          .filter((row) => row.side === side)
          .toSorted((a, b) => b.net_worth - a.net_worth)
        return (
          <section key={team.id}>
            <h2 className="match-page__team">
              <Link to={`/teams/${team.id}`}>
                <TeamLogo url={team.logoUrl} />
                {team.name}
              </Link>
              {match.winner !== null && <ResultBadge won={match.winner === side + 1} />}
            </h2>
            {rows.length === 0 ? (
              <p>No player stats.</p>
            ) : (
              <StatsTable
                caption={`${team.name}'s players`}
                columns={COLUMNS}
                rows={rows}
                rowKey={(row) => row.account_id}
              />
            )}
          </section>
        )
      })}
    </SitePage>
  )
}
