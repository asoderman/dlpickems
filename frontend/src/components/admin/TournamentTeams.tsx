import type { Player, TeamDetailsRow, TeamSummary } from '../../types'
import { AdminSelect } from './AdminSelect'
import { DeleteButton } from './DeleteButton'
import type { TournamentPatch, TournamentSummary } from './types'

/** The teams taking part in a tournament. Its matches are found through them. */
export function TournamentTeams({
  tournament,
  teams,
  details,
  players,
  onChange,
}: {
  tournament: TournamentSummary
  teams: TeamSummary[]
  details: TeamDetailsRow[]
  players: Player[]
  onChange: (changes: TournamentPatch, done: string) => Promise<unknown>
}) {
  const { region, team_ids } = tournament
  const regionOf = new Map(details.map((row) => [row.team_id, row.region]))
  const inRegion = (team: TeamSummary) =>
    region !== null && regionOf.get(team.id) === region

  const playing = teams.filter((team) => team_ids.includes(team.id))
  // Teams from the tournament's region first: they are the likely ones.
  const others = teams
    .filter((team) => !team_ids.includes(team.id))
    .toSorted(
      (a, b) =>
        Number(inRegion(b)) - Number(inRegion(a)) || a.name.localeCompare(b.name),
    )
  const regional = others.filter(inRegion)

  return (
    <div>
      <h3>Participants</h3>
      {playing.length === 0 && (
        <p className="admin-hint">
          None yet. Add the teams that played to only look for matches between them.
        </p>
      )}
      <ul className="admin-list">
        {playing.map((team) => {
          const roster = players.filter((player) => player.team_id === team.id)
          const linked = roster.filter((player) => player.account_id !== null).length
          return (
            <li key={team.id}>
              <strong>{team.name}</strong>
              <span className={linked === 0 ? 'admin-warning' : 'admin-muted'}>
                {linked}/{roster.length} Steam linked
              </span>
              <DeleteButton
                label="Remove"
                name={team.name}
                onDelete={() =>
                  onChange(
                    { remove_team_ids: [team.id] },
                    `Removed ${team.name} from ${tournament.name}`,
                  )
                }
              >
                If this week&apos;s draft hasn&apos;t locked yet, users who picked its
                players lose them and get their souls back. Random qualifying players
                from it are drawn again once the right team is added.
              </DeleteButton>
            </li>
          )
        })}
      </ul>
      <div className="admin-row">
        <AdminSelect
          label="Add a team"
          value=""
          onChange={(value) => {
            const team = others.find((row) => row.id === Number(value))
            if (team !== undefined) {
              void onChange({ add_team_ids: [team.id] }, `Added ${team.name} to ${tournament.name}`)
            }
          }}
          placeholder={others.length === 0 ? 'No other teams' : 'Choose a team'}
          options={others.map((team) => ({
            value: String(team.id),
            label: `${team.name} (${regionOf.get(team.id) ?? 'no region'})`,
          }))}
          disabled={others.length === 0}
        />
        {regional.length > 1 && (
          <button
            type="button"
            onClick={() =>
              onChange(
                { add_team_ids: regional.map((team) => team.id) },
                `Added ${regional.length} teams to ${tournament.name}`,
              )
            }
          >
            Add all {region} teams
          </button>
        )}
      </div>
    </div>
  )
}
