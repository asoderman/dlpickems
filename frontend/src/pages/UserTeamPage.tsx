import { useParams } from 'react-router-dom'
import { DraftedList } from '../components/DraftedList'
import { DraftResult } from '../components/DraftResult'
import { SitePage } from '../components/SitePage'
import { MAX_TEAM_SIZE } from '../constants'
import { useFetch } from '../hooks/useFetch'
import { useSession } from '../hooks/useSession'
import type { DraftedPlayer, TeamSummary, UserTeam } from '../types'

export function UserTeamPage() {
  const { id } = useParams()
  const { user } = useSession()
  const { data: userTeam, error } = useFetch<UserTeam>(`/user-teams/${id}`)
  const teams = useFetch<TeamSummary[]>('/teams')

  if (userTeam === null || teams.data === null) {
    return (
      <SitePage error={error ?? teams.error} loading>
        {null}
      </SitePage>
    )
  }

  const teamNames = new Map(teams.data.map((team) => [team.id, team.name]))
  const teamName = (player: DraftedPlayer) =>
    player.team_id === null ? undefined : teamNames.get(player.team_id)
  return (
    <SitePage>
      <h1>{userTeam.owner_name ?? userTeam.name}</h1>
      <p className="site-page__subtitle">
        {userTeam.week_name !== null && `${userTeam.week_name} · `}
        {userTeam.hidden
          ? 'Players are hidden until teams lock'
          : `${userTeam.players.length} of ${MAX_TEAM_SIZE} players drafted`}
      </p>
      {userTeam.score === null ? (
        <DraftedList players={userTeam.players} teamName={teamName} />
      ) : (
        <>
          {!userTeam.final && (
            <p className="notice">
              Scored so far. This can change until all results are in.
            </p>
          )}
          <DraftResult
            total={userTeam.score}
            own={user?.id === userTeam.user_id}
            players={userTeam.players}
            teamName={teamName}
            scoreOf={(player) =>
              userTeam.breakdown.find((row) => row.slot_id === player.slot_id)
            }
            scores={userTeam.breakdown}
            week={userTeam.week_starts_on}
            final={userTeam.final}
            percentile={userTeam.standing?.percentile ?? null}
            otherScores={userTeam.other_scores}
            comparedWith="other drafts"
            standing={userTeam.standing}
          />
        </>
      )}
    </SitePage>
  )
}
