import { useParams } from 'react-router-dom'
import { MatchList } from '../components/MatchList'
import { PastPlayers, StandInList } from '../components/PlayedFor'
import { PlayerCard } from '../components/PlayerCard'
import { SitePage } from '../components/SitePage'
import { TeamLogo } from '../components/TeamLogo'
import { formatPeriod } from '../format'
import { useFetch } from '../hooks/useFetch'
import { formatRecord, wonBy } from '../record'
import type {
  MatchSummary,
  StandIn,
  Team,
  TeamDetails,
  TeamHistory,
} from '../types'

/** On a roster player who is out, or will be. */
function OutNote({ entry }: { entry: StandIn }) {
  return (
    <small className="player-card__out">
      Out · {formatPeriod(entry.starts_at, entry.ends_at)}
      {entry.player !== null && <span>{entry.player.name} stands in</span>}
    </small>
  )
}

export function TeamPage() {
  const { id } = useParams()
  const { data: team, error } = useFetch<Team>(`/teams/${id}`)
  const details = useFetch<TeamDetails>(`/teams/${id}/details`)
  const matchesFetch = useFetch<MatchSummary[]>(`/teams/${id}/matches`)
  const history = useFetch<TeamHistory>(`/teams/${id}/history`)
  const matches = matchesFetch.data

  if (
    team === null ||
    details.data === null ||
    history.data === null ||
    matches === null
  ) {
    return (
      <SitePage
        error={error ?? details.error ?? history.error ?? matchesFetch.error}
        loading
      >
        {null}
      </SitePage>
    )
  }

  const { stand_ins: standIns, past_players: pastPlayers } = history.data
  // The latest entry comes first, but the next one matters more.
  const outNote = (playerId: number) => {
    const entry = standIns.findLast(
      (row) => row.absent?.id === playerId && row.status !== 'past',
    )
    return entry && <OutNote entry={entry} />
  }
  const record = formatRecord(matches.map((match) => wonBy(match, team.id)))
  return (
    <SitePage>
      <h1>
        <TeamLogo url={team.logo_url} />
        {team.name}
      </h1>
      <p className="site-page__subtitle">
        {[details.data.region, `Win – Loss: ${record}`].filter(Boolean).join(' · ')}
      </p>
      <section>
        <h2>Roster</h2>
        {team.players.length === 0 ? (
          <p>No players.</p>
        ) : (
          <ul className="team-display__players">
            {team.players.map((player) => (
              <li key={player.id}>
                <PlayerCard
                  player={player}
                  extra={outNote(player.id)}
                />
              </li>
            ))}
          </ul>
        )}
      </section>
      <StandInList entries={standIns} />
      <PastPlayers rows={pastPlayers} />
      <section>
        <h2>Matches</h2>
        {matches.length === 0 ? (
          <p>No matches yet.</p>
        ) : (
          <MatchList matches={matches} teamId={team.id} />
        )}
      </section>
    </SitePage>
  )
}
