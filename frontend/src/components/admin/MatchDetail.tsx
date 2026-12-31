import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Match, Player, PlayerMatchStats } from '../../types'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { ParticipantTable } from './ParticipantTable'
import type { RunAction } from './useAdminAction'
import type { ParticipantAssign } from './types'

const statsColumns: AdminTableColumn<PlayerMatchStats>[] = [
  { header: 'Player', render: (stats) => stats.player_name },
  { header: 'K/D/A', render: (stats) => `${stats.kills}/${stats.deaths}/${stats.assists}` },
  { header: 'Player dmg', render: (stats) => stats.player_damage.toLocaleString() },
  { header: 'Gun dmg', render: (stats) => stats.gun_damage.toLocaleString() },
  { header: 'Spirit dmg', render: (stats) => stats.spirit_damage.toLocaleString() },
  { header: 'Melee dmg', render: (stats) => stats.melee_damage.toLocaleString() },
  { header: 'Healing', render: (stats) => stats.healing.toLocaleString() },
  { header: 'Net worth', render: (stats) => stats.net_worth.toLocaleString() },
  { header: 'Objective dmg', render: (stats) => stats.objective_damage.toLocaleString() },
  { header: 'Jungle dmg', render: (stats) => stats.jungle_damage.toLocaleString() },
  { header: 'Denies', render: (stats) => stats.denies },
  { header: 'Melee kills', render: (stats) => stats.melee_kills },
  { header: 'Ability kills', render: (stats) => stats.ability_kills },
  { header: 'Heal prevented', render: (stats) => stats.healing_prevented.toLocaleString() },
  { header: 'Barrier', render: (stats) => stats.barrier.toLocaleString() },
  { header: 'Mitigated', render: (stats) => stats.damage_mitigated.toLocaleString() },
]

/** Who played in one match, and the stats that count for each known player. */
export function MatchDetail({
  matchId,
  players,
  run,
  onChanged,
}: {
  matchId: number
  players: Player[]
  run: RunAction
  onChanged: () => Promise<unknown>
}) {
  const { data: match, error, reload } = useListFetch<Match>(`/matches/${matchId}`)

  if (match === null) {
    return <p className={error === null ? undefined : 'error'}>{error ?? 'Loading…'}</p>
  }

  const assign = (accountId: number, choice: ParticipantAssign) =>
    void run(async () => {
      await send('PUT', `/matches/${match.id}/participants/${accountId}`, choice)
      await Promise.all([reload(), onChanged()])
    }, 'Player updated')

  return (
    <>
      <div className="admin-columns">
        {[match.team1_name, match.team2_name].map((team, side) => (
          <div key={side}>
            <h3>{team}</h3>
            <ParticipantTable
              participants={match.participants.filter((row) => row.side === side)}
              players={players}
              onAssign={assign}
            />
          </div>
        ))}
      </div>
      <h3>Saved player stats</h3>
      <AdminTable
        columns={statsColumns}
        rows={match.player_stats}
        rowKey={(stats) => stats.id}
      />
    </>
  )
}
