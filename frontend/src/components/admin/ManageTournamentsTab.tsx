import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type {
  MatchSummary,
  Region,
  Tournament,
  TournamentCreate,
  TournamentPatch,
  TournamentSummary,
} from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminTable } from './AdminTable'
import { AdminStatusMessage } from './AdminStatusMessage'
import { readError, type AdminStatus } from './error'
import { matchSummaryColumns } from './MatchSummaryColumns'
import { REGION_OPTIONS } from './regions'
import { errorStatus, send } from './request'

/**
 * Admin tab for tournaments: create one, edit its name/region, and manage the
 * matches assigned to it. Only unassigned matches (no tournament) can be added.
 */
export function ManageTournamentsTab() {
  const tournaments = useListFetch<TournamentSummary[]>('/tournaments')
  const matches = useListFetch<MatchSummary[]>('/matches')

  const [selectedId, setSelectedId] = useState('')
  const [selected, setSelected] = useState<Tournament | null>(null)
  const [name, setName] = useState('')
  const [region, setRegion] = useState('') // '' = no region
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const [addMatchId, setAddMatchId] = useState('')
  const [addStatus, setAddStatus] = useState<AdminStatus | null>(null)

  const [createName, setCreateName] = useState('')
  const [createRegion, setCreateRegion] = useState('')
  const [createStatus, setCreateStatus] = useState<AdminStatus | null>(null)

  const [scoreStatus, setScoreStatus] = useState<AdminStatus | null>(null)

  const allTournaments = tournaments.data ?? []
  const outdated = allTournaments.filter((t) => t.outdated_schemes.length > 0)
  const allMatches = matches.data ?? []
  const selectedTournament = allTournaments.find((t) => t.id === Number(selectedId))
  const freeMatches = allMatches.filter((match) => match.tournament_id === null)

  async function loadDetail(tournamentId: number) {
    const response = await fetch(`/tournaments/${tournamentId}`)
    if (response.ok) {
      setSelected((await response.json()) as Tournament)
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  function selectTournament(value: string) {
    setSelectedId(value)
    const tournament = allTournaments.find((t) => t.id === Number(value))
    if (tournament === undefined) {
      setSelected(null)
      return
    }
    setName(tournament.name)
    setRegion(tournament.region ?? '')
    setStatus(null)
    setAddStatus(null)
    setAddMatchId('')
    void loadDetail(tournament.id)
  }

  async function saveTournament() {
    const tournament = selectedTournament
    if (tournament === undefined) {
      return
    }
    const payload: TournamentPatch = {}
    if (name !== tournament.name) {
      payload.name = name
    }
    const nextRegion = region === '' ? null : (region as Region)
    if (nextRegion !== tournament.region) {
      payload.region = nextRegion
    }
    if (Object.keys(payload).length === 0) {
      setStatus({ kind: 'ok', text: 'No changes to save' })
      return
    }
    const response = await fetch(`/tournaments/${tournament.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: 'Saved' })
      await tournaments.reload()
      await loadDetail(tournament.id)
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function addMatch(value: string) {
    setAddMatchId(value)
    const tournament = selectedTournament
    if (tournament === undefined || value === '') {
      return
    }
    const match = allMatches.find((m) => m.id === Number(value))
    if (match === undefined) {
      return
    }
    const response = await fetch(`/tournaments/${tournament.id}/matches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ match_id: match.id }),
    })
    if (response.ok) {
      setAddStatus({
        kind: 'ok',
        text: `Added match to ${tournament.name}`,
      })
      setAddMatchId('')
      await Promise.all([tournaments.reload(), matches.reload()])
      await loadDetail(tournament.id)
    } else {
      setAddStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function removeMatch(matchId: number) {
    const tournament = selectedTournament
    if (tournament === undefined) {
      return
    }
    const response = await fetch(
      `/tournaments/${tournament.id}/matches/${matchId}`,
      { method: 'DELETE' },
    )
    if (response.ok) {
      setAddStatus({ kind: 'ok', text: `Removed match from ${tournament.name}` })
      await Promise.all([tournaments.reload(), matches.reload()])
      await loadDetail(tournament.id)
    } else {
      setAddStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function rescore(tournament: TournamentSummary) {
    try {
      for (const scheme_id of tournament.outdated_schemes) {
        await send('POST', `/scores/tournament/${tournament.id}`, { scheme_id })
      }
      setScoreStatus({ kind: 'ok', text: `Rescored ${tournament.name}` })
    } catch (error) {
      setScoreStatus(errorStatus(error))
    }
    await tournaments.reload()
  }

  async function createTournament() {
    if (createName === '') {
      return
    }
    const payload: TournamentCreate = { name: createName }
    if (createRegion !== '') {
      payload.region = createRegion as Region
    }
    const response = await fetch('/tournaments', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) {
      setCreateStatus({ kind: 'ok', text: `Created ${createName}` })
      setCreateName('')
      setCreateRegion('')
      await tournaments.reload()
    } else {
      setCreateStatus({ kind: 'error', text: await readError(response) })
    }
  }

  return (
    <section>
      <h2>Tournaments</h2>
      {outdated.length > 0 && (
        <>
          <p>
            Match stats changed since these tournaments were scored. Rescoring replaces
            their saved scores, using every user team&apos;s current players and items.
          </p>
          <ul>
            {outdated.map((tournament) => (
              <li key={tournament.id}>
                {tournament.name}{' '}
                <button type="button" onClick={() => void rescore(tournament)}>
                  Rescore
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <AdminStatusMessage status={scoreStatus} />
      <AdminSelect
        label="Select tournament"
        value={selectedId}
        onChange={selectTournament}
        placeholder="Choose a tournament"
        options={allTournaments.map((tournament) => ({
          value: String(tournament.id),
          label:
            tournament.region === null
              ? tournament.name
              : `${tournament.name} (${tournament.region})`,
        }))}
      />

      {selected !== null && (
        <>
          <div className="admin-row">
            <AdminField label="Name" value={name} onChange={setName} maxLength={128} />
            <AdminSelect
              label="Region"
              value={region}
              onChange={setRegion}
              nullLabel="(no region)"
              options={REGION_OPTIONS}
            />
            <button type="button" onClick={() => void saveTournament()}>
              Save
            </button>
          </div>
          <AdminStatusMessage status={status} />

          <h3>Matches</h3>
          {selected.matches.length === 0 ? (
            <p>No matches assigned yet.</p>
          ) : (
            <AdminTable
              columns={[
                ...matchSummaryColumns,
                {
                  header: '',
                  render: (match: MatchSummary) => (
                    <button
                      type="button"
                      onClick={() => void removeMatch(match.id)}
                    >
                      Remove
                    </button>
                  ),
                },
              ]}
              rows={selected.matches}
              rowKey={(match) => match.id}
            />
          )}

          <h3>Add match</h3>
          <AdminSelect
            label="Match without a tournament"
            value={addMatchId}
            onChange={addMatch}
            placeholder={
              freeMatches.length === 0 ? 'No unassigned matches' : 'Choose a match'
            }
            options={freeMatches.map((match) => ({
              value: String(match.id),
              label: `${new Date(match.date_played).toLocaleDateString()} ${
                match.team1_name
              } vs ${match.team2_name}`,
            }))}
            disabled={freeMatches.length === 0}
          />
          <AdminStatusMessage status={addStatus} />
        </>
      )}

      <h3>Create tournament</h3>
      <div className="admin-row">
        <AdminField label="Name" value={createName} onChange={setCreateName} maxLength={128} />
        <AdminSelect
          label="Region"
          value={createRegion}
          onChange={setCreateRegion}
          nullLabel="(no region)"
          options={REGION_OPTIONS}
        />
        <button type="button" onClick={() => void createTournament()}>
          Create
        </button>
      </div>
      <AdminStatusMessage status={createStatus} />
    </section>
  )
}
