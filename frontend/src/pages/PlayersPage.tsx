import { Link } from 'react-router-dom'
import { ListPage } from '../components/ListPage'
import type { Player } from '../types'

export function PlayersPage() {
  return (
    <ListPage<Player> title="Players" url="/players">
      {(player) => <Link to={`/players/${player.id}`}>{player.name}</Link>}
    </ListPage>
  )
}
