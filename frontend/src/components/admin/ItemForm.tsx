import { useState } from 'react'
import { statLabel } from '../../itemEffects'
import type { Item, StatEffect } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { IconPicker } from './IconPicker'
import { STAT_OPTIONS } from './stats'

type EffectRow = { id: number; stat: string; multiplier: string; add_points: string }

export type ItemDraft = { icon: string | null; effects: StatEffect[] }

/** An item's icon and effects. Its name and description are edited elsewhere. */
export function ItemForm({
  item,
  name,
  submitLabel,
  disabled = false,
  onSubmit,
}: {
  item?: Item
  /** Used for the icon preview. */
  name: string
  submitLabel: string
  disabled?: boolean
  onSubmit: (draft: ItemDraft) => void
}) {
  const [icon, setIcon] = useState(item?.icon ?? null)
  const [effects, setEffects] = useState<EffectRow[]>(() =>
    (item?.effects ?? [{ stat: 'damage', multiplier: 1, add_points: 0 }]).map(
      (effect, id) => ({
        id,
        stat: effect.stat,
        multiplier: String(effect.multiplier),
        add_points: String(effect.add_points),
      }),
    ),
  )

  const incomplete = effects.some(
    (effect) => effect.multiplier === '' || effect.add_points === '',
  )

  // The backend keeps one effect per stat.
  const repeated = new Set(effects.map((row) => row.stat)).size < effects.length

  function setEffect(id: number, patch: Partial<EffectRow>) {
    setEffects((prev) => prev.map((row) => (row.id === id ? { ...row, ...patch } : row)))
  }

  function addEffect() {
    setEffects((prev) => [
      ...prev,
      {
        id: Math.max(-1, ...prev.map((row) => row.id)) + 1,
        stat: 'damage',
        multiplier: '1',
        add_points: '0',
      },
    ])
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit({
          icon,
          effects: effects.map((effect) => ({
            stat: effect.stat,
            multiplier: Number(effect.multiplier),
            add_points: Number(effect.add_points),
          })),
        })
      }}
    >
      <IconPicker value={icon} onChange={setIcon} name={name} />
      <h3>Effects</h3>
      {effects.length === 0 && <p className="admin-hint">No effects.</p>}
      {effects.map((effect) => (
        <div key={effect.id} className="admin-row">
          <AdminSelect
            label="Stat"
            value={effect.stat}
            onChange={(stat) => setEffect(effect.id, { stat })}
            options={STAT_OPTIONS}
          />
          <AdminField
            label="Multiplier"
            value={effect.multiplier}
            onChange={(multiplier) => setEffect(effect.id, { multiplier })}
            type="number"
            placeholder="e.g. 1.25"
          />
          <AdminField
            label="Add points / unit"
            value={effect.add_points}
            onChange={(add_points) => setEffect(effect.id, { add_points })}
            type="number"
            placeholder="e.g. -1"
          />
          <button
            type="button"
            aria-label={`Remove ${statLabel(effect.stat)} effect`}
            onClick={() => setEffects((prev) => prev.filter((row) => row.id !== effect.id))}
          >
            Remove
          </button>
        </div>
      ))}
      {repeated && <p className="error">Use each stat only once.</p>}
      <div className="admin-row">
        <button type="button" onClick={addEffect}>
          Add effect
        </button>
        <button
          type="submit"
          className="admin-primary"
          disabled={disabled || incomplete || repeated}
        >
          {submitLabel}
        </button>
      </div>
    </form>
  )
}
