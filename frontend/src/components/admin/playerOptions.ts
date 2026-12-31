import type { Player, TeamSummary } from '../../types'
import type { AdminSelectOption } from './AdminSelect'

/** Every player with their team, those of `teamId` first. */
export function playerOptions(
  players: Player[],
  teams: TeamSummary[],
  teamId: number | null = null,
): AdminSelectOption[] {
  const names = new Map(teams.map((team) => [team.id, team.name]))
  const isFirst = (player: Player) => teamId !== null && player.team_id === teamId
  return players
    .toSorted(
      (a, b) =>
        Number(isFirst(b)) - Number(isFirst(a)) || a.name.localeCompare(b.name),
    )
    .map((player) => ({
      value: String(player.id),
      label: `${player.name} (${names.get(player.team_id ?? 0) ?? 'no team'})`,
    }))
}

export function teamOptions(teams: TeamSummary[]): AdminSelectOption[] {
  return teams
    .map((team) => ({ value: String(team.id), label: team.name }))
    .toSorted((a, b) => a.label.localeCompare(b.label))
}
