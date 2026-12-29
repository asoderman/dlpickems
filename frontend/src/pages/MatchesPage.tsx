import { MatchList } from '../components/MatchList'
import { SitePage } from '../components/SitePage'
import { useFetch } from '../hooks/useFetch'
import type { MatchSummary } from '../types'

/** Groups keep the matches' order, so the latest tournament comes first. */
function byTournament(matches: MatchSummary[]) {
  const groups = new Map<number | null, { name: string; matches: MatchSummary[] }>()
  for (const match of matches) {
    const group = groups.get(match.tournament_id)
    if (group === undefined) {
      groups.set(match.tournament_id, {
        name: match.tournament_name ?? 'Other matches',
        matches: [match],
      })
    } else {
      group.matches.push(match)
    }
  }
  return [...groups]
}

export function MatchesPage() {
  const { data: matches, error } = useFetch<MatchSummary[]>('/matches')

  return (
    <SitePage error={error} loading={matches === null}>
      <h1>Matches</h1>
      {matches?.length === 0 && <p>No matches yet.</p>}
      {byTournament(matches ?? []).map(([id, group]) => (
        <section key={id}>
          <h2>{group.name}</h2>
          <MatchList matches={group.matches} />
        </section>
      ))}
    </SitePage>
  )
}
