import { useMemo } from 'react'
import type { TeamDetailsRow, TeamSummary, TeamWithRegion } from '../types'
import { useFetch } from './useFetch'

/** Real-world teams by id, with their regions. */
export function useTeamsById() {
  const teams = useFetch<TeamSummary[]>('/teams')
  // Only for the region in tooltips, which do without if this fails.
  const details = useFetch<TeamDetailsRow[]>('/teams/details')

  const data = useMemo(() => {
    if (teams.data === null) {
      return null
    }
    const regions = new Map(details.data?.map((row) => [row.team_id, row.region]))
    return new Map<number, TeamWithRegion>(
      teams.data.map((team) => [
        team.id,
        { ...team, region: regions.get(team.id) ?? null },
      ]),
    )
  }, [teams.data, details.data])

  return { data, error: teams.error }
}
