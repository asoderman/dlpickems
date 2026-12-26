import { Link } from 'react-router-dom'
import { ListPage } from '../components/ListPage'
import type { TeamSummary } from '../types'

export function TeamsPage() {
  return (
    <ListPage<TeamSummary> title="Teams" url="/teams">
      {(team) => <Link to={`/teams/${team.id}`}>{team.name}</Link>}
    </ListPage>
  )
}
