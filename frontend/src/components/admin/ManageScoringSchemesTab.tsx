import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import { STAT_KEYS } from '../../itemEffects'
import type { ScoringScheme, StatKey } from '../../types'
import { AdminField } from './AdminField'
import { AdminToast } from './AdminToast'
import { CreatePanel } from './CreatePanel'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { InlineEdit } from './InlineEdit'
import { useAdminAction } from './useAdminAction'

const STAT_LABELS: Record<StatKey, string> = {
  kills: 'Kill',
  deaths: 'Death',
  assists: 'Assist',
  damage: '1k damage',
  healing: '1k healing',
  net_worth: '1k net worth',
  objective_damage: '1k objective damage',
  jungle_damage: '1k jungle damage',
  denies: 'Deny',
  melee_kills: 'Melee kill',
  ability_kills: 'Ability kill',
  healing_prevented: '1k healing prevented',
  barrier: '1k barrier',
  damage_mitigated: '1k damage mitigated',
  gun_damage: '1k gun damage',
  spirit_damage: '1k spirit damage',
  melee_damage: '1k melee damage',
}

/** Admin tab for scoring schemes: how many points each stat is worth. */
export function ManageScoringSchemesTab() {
  const schemes = useListFetch<ScoringScheme[]>('/scoring-schemes')
  const { status, run, dismiss } = useAdminAction()
  const [search, setSearch] = useState('')

  const [name, setName] = useState('')
  const [points, setPoints] = useState<Partial<Record<StatKey, string>>>({})
  const [isDefault, setIsDefault] = useState(false)

  // Blank fields in a new scheme copy the default one.
  const base = schemes.data?.find((scheme) => scheme.is_default)?.points

  const patch = (
    scheme: ScoringScheme,
    changes: Partial<Omit<ScoringScheme, 'id' | 'points'>> & {
      /** Only the stats that change. */
      points?: Partial<ScoringScheme['points']>
    },
  ) =>
    run(async () => {
      await send('PATCH', `/scoring-schemes/${scheme.id}`, changes)
      await schemes.reload()
    }, `Saved ${changes.name ?? scheme.name}`)

  const columns: DataTableColumn<ScoringScheme>[] = [
    {
      header: 'Name',
      value: (scheme) => scheme.name,
      searchable: true,
      render: (scheme) => (
        <InlineEdit
          label={`Name of ${scheme.name}`}
          value={scheme.name}
          maxLength={64}
          onCommit={(next) => patch(scheme, { name: next })}
        />
      ),
    },
    ...STAT_KEYS.map(
      (key): DataTableColumn<ScoringScheme> => ({
        header: STAT_LABELS[key],
        value: (scheme) => scheme.points[key] ?? null,
        numeric: true,
        render: (scheme) => (
          <InlineEdit
            label={`Points per ${STAT_LABELS[key]} in ${scheme.name}`}
            value={String(scheme.points[key] ?? '')}
            type="number"
            onCommit={(value) =>
              patch(scheme, { points: { [key]: Number(value) } })
            }
          />
        ),
      }),
    ),
    {
      header: 'Default',
      render: (scheme) =>
        scheme.is_default ? (
          <span className="admin-badge">Default</span>
        ) : (
          <button type="button" onClick={() => void patch(scheme, { is_default: true })}>
            Make default
          </button>
        ),
    },
    {
      header: '',
      numeric: true,
      render: (scheme) =>
        // There always has to be a default.
        !scheme.is_default && (
        <DeleteButton
          name={scheme.name}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/scoring-schemes/${scheme.id}`)
              await schemes.reload()
            }, `Deleted ${scheme.name}`)
          }
        >
          A scheme that saved scores use can&apos;t be deleted. This can&apos;t be undone.
        </DeleteButton>
      ),
    },
  ]

  function create() {
    const entered = Object.fromEntries(
      Object.entries(points)
        .filter(([, value]) => value.trim() !== '')
        .map(([key, value]) => [key, Number(value)]),
    )
    void run(async () => {
      await send('POST', '/scoring-schemes', {
        name: name.trim(),
        points: { ...base, ...entered },
        is_default: isDefault,
      })
      setName('')
      setPoints({})
      setIsDefault(false)
      await schemes.reload()
    }, `Created ${name.trim()}`)
  }

  return (
    <section>
      <h2>Scoring schemes</h2>
      <p className="admin-hint">
        Points for each stat, in whole numbers. Click a cell to edit it. Items can give
        points for a stat that is worth 0 here.
      </p>

      <CreatePanel title="New scheme" disabled={name.trim() === ''} onSubmit={create}>
        <AdminField label="Name" value={name} onChange={setName} maxLength={64} />
        {STAT_KEYS.map((key) => (
          <AdminField
            key={key}
            label={STAT_LABELS[key]}
            value={points[key] ?? ''}
            placeholder={base === undefined ? undefined : String(base[key])}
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
      </CreatePanel>

      <DataTable
        columns={columns}
        rows={schemes.data}
        error={schemes.error}
        total={schemes.data?.length ?? 0}
        rowKey={(scheme) => scheme.id}
        noun="schemes"
        search={search}
        onSearch={setSearch}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}
