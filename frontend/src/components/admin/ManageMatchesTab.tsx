import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Match, MatchSummary, Player } from '../../types'
import { AdminField } from './AdminField'
import { AdminToast } from './AdminToast'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { InlineSelect } from './InlineSelect'
import { MatchDetail } from './MatchDetail'
import { matchSummaryColumns } from './MatchSummaryColumns'
import { useAdminAction } from './useAdminAction'
import type { MatchReimport, TournamentSummary } from './types'

const NO_TOURNAMENT = 'none'

/**
 * Admin tab for matches: import one by its Valve id, set its tournament, and
 * open a row to see who played.
 */
export function ManageMatchesTab() {
  const matches = useListFetch<MatchSummary[]>('/matches')
  const players = useListFetch<Player[]>('/players')
  const tournaments = useListFetch<TournamentSummary[]>('/tournaments')
  const { status, run, dismiss } = useAdminAction()

  const [valveId, setValveId] = useState('')
  const [importing, setImporting] = useState(false)
  const [reimporting, setReimporting] = useState(false)
  // Remounts the open match so it reloads after being imported again.
  const [version, setVersion] = useState(0)

  const [search, setSearch] = useState('')
  const [tournamentFilter, setTournamentFilter] = useState('')
  const [incompleteOnly, setIncompleteOnly] = useState(false)
  // Links from elsewhere can name the match to open.
  const [params] = useSearchParams()
  const [openId, setOpenId] = useState<number | null>(
    () => Number(params.get('match')) || null,
  )

  const tournamentNames = new Map(
    (tournaments.data ?? []).map((tournament) => [tournament.id, tournament.name]),
  )
  const tournamentOptions = (tournaments.data ?? []).map((tournament) => ({
    value: String(tournament.id),
    label: tournament.name,
  }))

  const rows = matches.data?.filter(
    (match) =>
      (tournamentFilter === '' ||
        String(match.tournament_id ?? NO_TOURNAMENT) === tournamentFilter) &&
      (!incompleteOnly || match.unmatched_accounts > 0),
  )

  async function importMatch() {
    setImporting(true)
    await run(async () => {
      const match = await send<Match>('POST', '/matches/import', {
        match_id: Number(valveId),
      })
      await matches.reload()
      // Make sure the new match isn't filtered out, then open it.
      setSearch('')
      setTournamentFilter('')
      setIncompleteOnly(false)
      setOpenId(match.id)
      setVersion((value) => value + 1)
      setValveId('')
    }, `Imported match ${valveId}`)
    setImporting(false)
  }

  async function reimportAll() {
    setReimporting(true)
    await run(
      async () => {
        const result = await send<MatchReimport>('POST', '/matches/reimport')
        await matches.reload()
        setVersion((value) => value + 1)
        return result
      },
      ({ updated, failed }) =>
        `Imported ${updated} ${updated === 1 ? 'match' : 'matches'} again` +
        (failed.length > 0 ? `. Could not fetch ${failed.join(', ')}` : ''),
    )
    setReimporting(false)
  }

  const setTournament = (match: MatchSummary, value: string) =>
    run(async () => {
      await send('PUT', `/matches/${match.id}/tournament`, {
        tournament_id: value === '' ? null : Number(value),
      })
      await matches.reload()
    }, `Saved ${match.team1_name} vs ${match.team2_name}`)

  const columns: DataTableColumn<MatchSummary>[] = [
    ...matchSummaryColumns,
    {
      header: 'Tournament',
      value: (match) =>
        match.tournament_id === null
          ? null
          : (tournamentNames.get(match.tournament_id) ?? null),
      searchable: true,
      render: (match) => (
        <InlineSelect
          label={`Tournament of ${match.team1_name} vs ${match.team2_name}`}
          value={String(match.tournament_id ?? '')}
          options={tournamentOptions}
          nullLabel="None"
          onCommit={(value) => setTournament(match, value)}
        />
      ),
    },
    {
      header: '',
      numeric: true,
      render: (match) => (
        <DeleteButton
          name={`${match.team1_name} vs ${match.team2_name}`}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/matches/${match.id}`)
              setOpenId(null)
              await matches.reload()
            }, `Deleted ${match.team1_name} vs ${match.team2_name}`)
          }
        >
          This also deletes the match&apos;s player stats. You can import it again
          {match.valve_match_id !== null && ` with id ${match.valve_match_id}`}, but
          players picked for this match only are lost.
        </DeleteButton>
      ),
    },
  ]

  return (
    <section>
      <h2>Matches</h2>
      <p className="admin-hint">
        Open a row to see who played and link unknown accounts. A match with unknown
        players is missing their stats.
      </p>

      <form
        className="admin-card admin-row"
        onSubmit={(event) => {
          event.preventDefault()
          void importMatch()
        }}
      >
        <AdminField
          label="Import by Valve match id"
          value={valveId}
          onChange={setValveId}
          type="number"
        />
        <button
          type="submit"
          className="admin-primary"
          disabled={valveId === '' || importing}
        >
          {importing ? 'Importing…' : 'Import'}
        </button>
      </form>

      <div className="admin-card">
        <button
          type="button"
          disabled={reimporting || !matches.data?.length}
          onClick={() => void reimportAll()}
        >
          {reimporting ? 'Importing again…' : 'Re-import all matches'}
        </button>
        <p className="admin-hint">
          Fetches the stats of every imported match again, to fill in ones that were not
          tracked yet. Teams, tournaments and picked players stay as they are. Saved
          scores only change when you score a week again.
        </p>
      </div>

      <DataTable
        columns={columns}
        rows={rows ?? null}
        error={matches.error ?? tournaments.error ?? players.error}
        total={matches.data?.length ?? 0}
        rowKey={(match) => match.id}
        noun="matches"
        search={search}
        onSearch={setSearch}
        filters={
          <>
            <select
              aria-label="Filter by tournament"
              value={tournamentFilter}
              onChange={(event) => setTournamentFilter(event.target.value)}
            >
              <option value="">All tournaments</option>
              <option value={NO_TOURNAMENT}>No tournament</option>
              {tournamentOptions.map((tournament) => (
                <option key={tournament.value} value={tournament.value}>
                  {tournament.label}
                </option>
              ))}
            </select>
            <label className="admin-check">
              <input
                type="checkbox"
                checked={incompleteOnly}
                onChange={(event) => setIncompleteOnly(event.target.checked)}
              />
              Unknown players
            </label>
          </>
        }
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(match) => (
          <MatchDetail
            key={version}
            matchId={match.id}
            players={players.data ?? []}
            run={run}
            onChanged={matches.reload}
          />
        )}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}
