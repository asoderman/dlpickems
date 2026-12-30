import { useState } from 'react'
import { formatNumber } from '../../format'
import { useListFetch } from '../../hooks/useFetch'
import type { TeamSummary } from '../../types'
import { DataTable, type DataTableColumn } from './DataTable'
import { averagePoints } from './itemValue'
import type { Balance, PlayerValue } from './types'

/** What a player is expected to score if they play as many games as last week. */
function expected(player: PlayerValue): number {
  return player.points_per_game * player.last_games
}

function perTier(player: PlayerValue): number {
  return expected(player) / (player.price / 800)
}

/** Admin tab comparing what players cost with what they usually score. */
export function PlayerValuesTab() {
  const balance = useListFetch<Balance>('/scores/balance')
  const teams = useListFetch<TeamSummary[]>('/teams')
  const [search, setSearch] = useState('')
  const teamNames = new Map((teams.data ?? []).map((team) => [team.id, team.name]))
  const teamOf = (player: PlayerValue) =>
    player.team_id === null ? null : (teamNames.get(player.team_id) ?? null)

  const columns: DataTableColumn<PlayerValue>[] = [
    {
      header: 'Player',
      value: (row) => row.name,
      searchable: true,
      render: (row) => row.name,
    },
    { header: 'Team', value: teamOf, searchable: true, render: (row) => teamOf(row) ?? '—' },
    {
      header: 'Games',
      numeric: true,
      value: (row) => row.games,
      render: (row) => row.games,
    },
    {
      header: 'Points / game',
      numeric: true,
      value: (row) => row.points_per_game,
      render: (row) => row.points_per_game.toFixed(1),
    },
    {
      header: 'Games last week',
      numeric: true,
      value: (row) => row.last_games,
      render: (row) => row.last_games,
    },
    {
      header: 'Price',
      numeric: true,
      value: (row) => row.price,
      render: (row) => formatNumber(row.price),
    },
    {
      header: 'Expected points',
      numeric: true,
      value: expected,
      render: (row) => expected(row).toFixed(1),
    },
    {
      header: 'Per 800 souls',
      numeric: true,
      value: perTier,
      render: (row) => perTier(row).toFixed(1),
    },
  ]

  return (
    <section>
      <h2>Player values</h2>
      <p className="admin-hint">
        Without items, under the default scheme. Expected points assume a player plays as
        many games as in the latest week with results, which is also what sets their
        price.
        {balance.data !== null &&
          ` An average player scores ${averagePoints(balance.data).toFixed(1)} points per game, over ${formatNumber(balance.data.games)} player games.`}
      </p>
      <DataTable
        columns={columns}
        rows={balance.data?.players ?? null}
        error={balance.error ?? teams.error}
        total={balance.data?.players.length ?? 0}
        rowKey={(player) => player.id}
        noun="players"
        search={search}
        onSearch={setSearch}
      />
    </section>
  )
}
