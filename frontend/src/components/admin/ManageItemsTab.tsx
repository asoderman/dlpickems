import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import { summarizeEffect } from '../../itemEffects'
import type { Item, StatEffect } from '../../types'
import { ItemIcon } from '../ItemIcon'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { readError, type AdminStatus } from './error'
import { IconPicker } from './IconPicker'

const STAT_OPTIONS = [
  { value: 'kills', label: 'Kills' },
  { value: 'deaths', label: 'Deaths' },
  { value: 'assists', label: 'Assists' },
  { value: 'damage', label: 'Damage' },
  { value: 'healing', label: 'Healing' },
  { value: 'net_worth', label: 'Net worth' },
]

type EffectRow = {
  stat: string
  multiplier: string
  add_points: string
}

function emptyEffect(): EffectRow {
  return { stat: 'damage', multiplier: '1', add_points: '0' }
}

function parseEffects(rows: EffectRow[]): StatEffect[] {
  return rows
    .map((row) => ({
      stat: row.stat,
      multiplier: Number(row.multiplier),
      add_points: Number(row.add_points),
    }))
    .filter((e) => !Number.isNaN(e.multiplier) && !Number.isNaN(e.add_points))
}

export function ManageItemsTab() {
  const items = useListFetch<Item[]>('/items')

  const [editingId, setEditingId] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [icon, setIcon] = useState<string | null>(null)
  const [effects, setEffects] = useState<EffectRow[]>([emptyEffect()])
  const [status, setStatus] = useState<AdminStatus | null>(null)

  function beginEdit(item: Item) {
    setEditingId(item.id)
    setName(item.name)
    setDescription(item.description)
    setIcon(item.icon)
    setEffects(
      item.effects.map((e) => ({
        stat: e.stat,
        multiplier: String(e.multiplier),
        add_points: String(e.add_points),
      })),
    )
    if (item.effects.length === 0) {
      setEffects([emptyEffect()])
    }
    setStatus(null)
  }

  function resetForm() {
    setEditingId(null)
    setName('')
    setDescription('')
    setIcon(null)
    setEffects([emptyEffect()])
    setStatus(null)
  }

  function setEffect(index: number, patch: Partial<EffectRow>) {
    setEffects((prev) =>
      prev.map((row, i) => (i === index ? { ...row, ...patch } : row)),
    )
  }

  const columns: AdminTableColumn<Item>[] = [
    { header: 'Icon', render: (item) => <ItemIcon item={item} /> },
    { header: 'Name', render: (item) => item.name },
    {
      header: 'Effects',
      render: (item) => item.effects.map(summarizeEffect).join('; '),
    },
    {
      header: '',
      render: (item) => (
        <button type="button" onClick={() => beginEdit(item)}>
          Edit
        </button>
      ),
    },
  ]

  async function save() {
    const payload = {
      name,
      description,
      icon,
      effects: parseEffects(effects),
    }
    const response = await fetch(
      editingId === null ? '/items' : `/items/${editingId}`,
      {
        method: editingId === null ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    )
    if (response.ok) {
      setStatus({ kind: 'ok', text: `Saved '${name}'` })
      resetForm()
      await items.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function remove() {
    if (editingId === null) {
      return
    }
    const response = await fetch(`/items/${editingId}`, { method: 'DELETE' })
    if (response.ok) {
      setStatus({ kind: 'ok', text: `Deleted '${name}'` })
      resetForm()
      await items.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  return (
    <section>
      <h2>Items</h2>
      <h3>{editingId === null ? 'New item' : `Editing: ${name}`}</h3>
      <div className="admin-row">
        <AdminField label="Name" value={name} onChange={setName} />
        <AdminField
          label="Description"
          value={description}
          onChange={setDescription}
        />
      </div>
      <IconPicker value={icon} onChange={setIcon} name={name} />
      <h4>Effects</h4>
      {effects.map((effect, index) => (
        <div key={index} className="admin-row">
          <AdminSelect
            label="Stat"
            value={effect.stat}
            onChange={(value) => setEffect(index, { stat: value })}
            options={STAT_OPTIONS}
          />
          <AdminField
            label="Multiplier"
            value={effect.multiplier}
            onChange={(value) => setEffect(index, { multiplier: value })}
            type="number"
            placeholder="e.g. 1.25"
          />
          <AdminField
            label="Add points / unit"
            value={effect.add_points}
            onChange={(value) => setEffect(index, { add_points: value })}
            type="number"
            placeholder="e.g. -1"
          />
          <button
            type="button"
            onClick={() => setEffects((prev) => prev.filter((_, i) => i !== index))}
          >
            Remove
          </button>
        </div>
      ))}
      <div className="admin-row">
        <button
          type="button"
          onClick={() => setEffects((prev) => [...prev, emptyEffect()])}
        >
          Add effect
        </button>
        <button type="button" onClick={() => void save()}>
          {editingId === null ? 'Create' : 'Save'}
        </button>
        {editingId !== null && (
          <button type="button" onClick={() => void remove()}>
            Delete
          </button>
        )}
        <button type="button" onClick={resetForm}>
          Reset
        </button>
      </div>
      <AdminStatusMessage status={status} />

      <h3>Items</h3>
      <AdminTable
        columns={columns}
        rows={items.data ?? []}
        rowKey={(item) => item.id}
      />
    </section>
  )
}