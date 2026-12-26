import { Link } from 'react-router-dom'
import { ListPage } from '../components/ListPage'
import type { MatchSummary } from '../types'

export function MatchesPage() {
  return (
    <ListPage<MatchSummary> title="Matches" url="/matches">
      {(match) => (
        <Link to={`/matches/${match.id}`}>
          {match.team1_name} vs {match.team2_name},{' '}
          {new Date(match.date_played).toLocaleString(undefined, {
            dateStyle: 'medium',
            timeStyle: 'short',
          })}
        </Link>
      )}
    </ListPage>
  )
}
