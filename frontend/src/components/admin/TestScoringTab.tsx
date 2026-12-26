import { useState } from 'react'
import { apiFetch } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import { statLabel } from '../../itemEffects'
import type {
  Item,
  MatchSummary,
  Player,
  ScoringScheme,
  TestScoreResult,
  TournamentSummary,
} from '../../types'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { readError, type AdminStatus } from './error'

const SLOTS = 6

export function TestScoringTab() {
  const schemes = useListFetch<ScoringScheme[]>('/scoring-schemes')
  const items = useListFetch<Item[]>('/items')
  const players = useListFetch<Player[]>('/players')
  const matches = useListFetch<MatchSummary[]>('/matches')
  const tournaments = useListFetch<TournamentSummary[]>('/tournaments')

  const [schemeId, setSchemeId] = useState('')
  const [tournamentId, setTournamentId] = useState('')
  const [selectedMatchIds, setSelectedMatchIds] = useState<Set<number>>(
    new Set(),
  )
  const [slots, setSlots] = useState<
    Array<{ playerId: string; items: [string, string, string] }>
  >(
    Array.from({ length: SLOTS }, () => ({ playerId: '', items: ['', '', ''] })),
  )
  const [result, setResult] = useState<TestScoreResult | null>(null)
  const [status, setStatus] = useState<AdminStatus | null>(null)
  const [busy, setBusy] = useState(false)

  const matchPool = (matches.data ?? []).filter(
    (match) =>
      tournamentId === '' || match.tournament_id === Number(tournamentId),
  )
  const schemeOptions = (schemes.data ?? []).map((scheme) => ({
    value: String(scheme.id),
    label: scheme.is_default ? `${scheme.name} (default)` : scheme.name,
  }))
  const tournamentOptions = (tournaments.data ?? []).map((tournament) => ({
    value: String(tournament.id),
    label: tournament.name,
  }))
  const playerOptions = (players.data ?? []).map((player) => ({
    value: String(player.id),
    label: player.name,
  }))
  const itemOptions = (items.data ?? []).map((item) => ({
    value: String(item.id),
    label: item.name,
  }))

  function toggleMatch(id: number) {
    setSelectedMatchIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  function setSlot(index: number, patch: Partial<{ playerId: string; items: [string, string, string] }>) {
    setSlots((prev) =>
      prev.map((slot, i) => (i === index ? { ...slot, ...patch } : slot)),
    )
  }

  function setSlotItem(index: number, position: 0 | 1 | 2, value: string) {
    setSlots((prev) =>
      prev.map((slot, i) => {
        if (i !== index) {
          return slot
        }
        const items: [string, string, string] = [...slot.items] as [string, string, string]
        items[position] = value
        return { ...slot, items }
      }),
    )
  }

  async function score() {
    const lineup = slots
      .filter((slot) => slot.playerId !== '')
      .map((slot) => ({
        player_id: Number(slot.playerId),
        item_ids: slot.items
          .filter((itemId) => itemId !== '')
          .map(Number),
      }))
    if (lineup.length === 0) {
      setStatus({ kind: 'error', text: 'Add at least one player to the test lineup.' })
      return
    }
    setBusy(true)
    try {
      const response = await apiFetch('/scores/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scheme_id: schemeId === '' ? null : Number(schemeId),
          tournament_id: tournamentId === '' ? null : Number(tournamentId),
          match_ids: [...selectedMatchIds],
          players: lineup,
        }),
      })
      if (response.ok) {
        setResult((await response.json()) as TestScoreResult)
        setStatus(null)
      } else {
        setResult(null)
        setStatus({ kind: 'error', text: await readError(response) })
      }
    } finally {
      setBusy(false)
    }
  }

  type ResultPlayer = TestScoreResult['players'][number]

  const resultColumns: AdminTableColumn<ResultPlayer>[] = [
    { header: 'Player', render: (player: ResultPlayer) => player.player_name },
    {
      header: 'Items',
      render: (player: ResultPlayer) =>
        player.items.length ? player.items.join(', ') : '—',
    },
    ...(['kills', 'deaths', 'assists', 'damage', 'healing', 'net_worth'] as const).map(
      (key) => ({
        header: statLabel(key),
        render: (p: ResultPlayer) => (p.points[key] ?? 0).toFixed(1),
      }),
    ),
    { header: 'Total', render: (player: ResultPlayer) => player.total.toFixed(1) },
  ]

  return (
    <section>
      <h2>Test Scoring</h2>
      <p className="admin-hint">
        Draft a temporary lineup (you can attach items to each player) and score
        it against a set of matches or a tournament. Nothing here is saved.
      </p>
      <div className="admin-card">
        <div className="admin-row">
          <AdminSelect
            label="Scoring scheme"
            value={schemeId}
            onChange={setSchemeId}
            nullLabel="(default scheme)"
            options={schemeOptions}
          />
          <AdminSelect
            label="Tournament (filters matches)"
            value={tournamentId}
            onChange={(value) => {
              setTournamentId(value)
              setSelectedMatchIds(new Set())
            }}
            nullLabel="(any match)"
            options={tournamentOptions}
          />
        </div>

        <h3>Matches</h3>
        <div className="admin-check-list">
          {matchPool.map((match) => (
            <label key={match.id} className="admin-check">
              <input
                type="checkbox"
                checked={selectedMatchIds.has(match.id)}
                onChange={() => toggleMatch(match.id)}
              />
              {match.team1_name} vs {match.team2_name}
              <span className="admin-muted">
                {new Date(match.date_played).toLocaleDateString()}
              </span>
            </label>
          ))}
          {matchPool.length === 0 && <p>No matches to select.</p>}
        </div>

      </div>

      <div className="admin-card">
        <h3>Test lineup</h3>
        {slots.map((slot, index) => (
          <div key={index} className="admin-row">
            <AdminSelect
              label={`Slot ${index + 1}`}
              value={slot.playerId}
              onChange={(value) => setSlot(index, { playerId: value })}
              nullLabel="(empty)"
              options={playerOptions}
            />
            {([0, 1, 2] as const).map((position) => (
              <AdminSelect
                key={position}
                label={`Item ${position + 1}`}
                value={slot.items[position]}
                onChange={(value) => setSlotItem(index, position, value)}
                nullLabel="(none)"
                options={itemOptions}
              />
            ))}
          </div>
        ))}

        <button
          type="button"
          className="admin-primary"
          onClick={() => void score()}
          disabled={busy}
        >
          {busy ? 'Scoring…' : 'Score test lineup'}
        </button>
        <AdminStatusMessage status={status} />
      </div>

      {result !== null && (
        <div className="admin-card">
          <h3>
            {result.scheme_name} — total: {result.total.toFixed(1)}
          </h3>
          <AdminTable
            columns={resultColumns}
            rows={result.players}
            rowKey={(player) => player.player_id}
          />
        </div>
      )}
    </section>
  )
}