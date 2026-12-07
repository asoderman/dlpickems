import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { ScoringScheme, StatKey } from '../../types'
import { AdminField } from './AdminField'
import { AdminStatusMessage } from './AdminStatusMessage'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { InlineEdit } from './InlineEdit'
import { readError, type AdminStatus } from './error'

const STAT_KEYS: StatKey[] = [
  'kills',
  'deaths',
  'assists',
  'damage',
  'healing',
  'net_worth',
]

const STAT_LABELS: Record<StatKey, string> = {
  kills: 'Points / kill',
  deaths: 'Points / death',
  assists: 'Points / assist',
  damage: 'Points / 1k damage',
  healing: 'Points / 1k healing',
  net_worth: 'Points / 1k net worth',
}

export function ManageScoringSchemesTab() {
  const schemes = useListFetch<ScoringScheme[]>('/scoring-schemes')

  const [name, setName] = useState('')
  const [points, setPoints] = useState<Record<StatKey, string>>(
    Object.fromEntries(STAT_KEYS.map((key) => [key, ''])) as Record<StatKey, string>,
  )
  const [isDefault, setIsDefault] = useState(false)
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const columns: AdminTableColumn<ScoringScheme>[] = [
    {
      header: 'Name',
      render: (scheme) => (
        <InlineEdit
          value={scheme.name}
          onCommit={(name) => void updateScheme(scheme, name)}
        />
      ),
    },
    ...STAT_KEYS.map((key) => ({
      header: STAT_LABELS[key],
      render: (scheme: ScoringScheme) => (
        <InlineEdit
          value={String(scheme.points[key])}
          type="number"
          onCommit={(value) => void updateSchemeStat(scheme, key, value)}
        />
      ),
    })),
    {
      header: 'Default',
      render: (scheme) => (scheme.is_default ? '✓' : ''),
    },
  ]

  async function updateScheme(scheme: ScoringScheme, name: string) {
    if (name === scheme.name) {
      return
    }
    const response = await fetch(`/scoring-schemes/${scheme.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: 'Saved' })
      await schemes.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function updateSchemeStat(scheme: ScoringScheme, key: StatKey, value: string) {
    const next = Number(value)
    if (Number.isNaN(next)) {
      return
    }
    if (next === scheme.points[key]) {
      return
    }
    const response = await fetch(`/scoring-schemes/${scheme.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ points: { ...scheme.points, [key]: next } }),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: 'Saved' })
      await schemes.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function createScheme() {
    if (name.trim() === '') {
      return
    }
    const parsed: Partial<Record<StatKey, number>> = {}
    for (const key of STAT_KEYS) {
      const value = points[key].trim()
      if (value !== '') {
        parsed[key] = Number(value)
      }
    }
    const response = await fetch('/scoring-schemes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, points: parsed, is_default: isDefault }),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: `Created scheme '${name}'` })
      setName('')
      setPoints(Object.fromEntries(STAT_KEYS.map((key) => [key, ''])) as Record<StatKey, string>)
      setIsDefault(false)
      await schemes.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  return (
    <section>
      <h2>Scoring Schemes</h2>
      <div className="admin-row">
        <AdminField label="Name" value={name} onChange={setName} />
        {STAT_KEYS.map((key) => (
          <AdminField
            key={key}
            label={STAT_LABELS[key]}
            value={points[key]}
            onChange={(value) => setPoints((prev) => ({ ...prev, [key]: value }))}
            type="number"
          />
        ))}
        <label className="admin-check">
          <input
            type="checkbox"
            checked={isDefault}
            onChange={(e) => setIsDefault(e.target.checked)}
          />
          Set as default
        </label>
        <button type="button" onClick={() => void createScheme()}>
          Create
        </button>
      </div>
      <AdminStatusMessage status={status} />

      <h3>Schemes</h3>
      <AdminTable
        columns={columns}
        rows={schemes.data ?? []}
        rowKey={(scheme) => scheme.id}
      />
    </section>
  )
}