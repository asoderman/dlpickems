import { useState } from 'react'
import type { AdminSelectOption } from './AdminSelect'

type InlineSelectProps = {
  /** `""` is the empty choice. */
  value: string
  /** What is being edited, for screen readers (e.g. "Team of Yoshi"). */
  label: string
  options: AdminSelectOption[]
  /** Name of the empty choice (e.g. "No team"). */
  nullLabel: string
  onCommit: (next: string) => Promise<unknown>
}

/**
 * A click-to-edit dropdown cell; picking an option saves it. It is only a real
 * dropdown while open, so scrolling or arrow keys can't change a row by accident.
 */
export function InlineSelect({
  value,
  label,
  options,
  nullLabel,
  onCommit,
}: InlineSelectProps) {
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState<string | null>(null)
  // After picking or cancelling, focus goes back to the cell.
  const [refocus, setRefocus] = useState(false)

  function close(focusCell: boolean) {
    setRefocus(focusCell)
    setEditing(false)
  }

  if (!editing) {
    const shown = saving ?? value
    const text = options.find((option) => option.value === shown)?.label ?? nullLabel
    return (
      <button
        type="button"
        className="admin-cell admin-cell--select"
        aria-label={`${label}: ${text}. Edit`}
        autoFocus={refocus}
        aria-disabled={saving !== null}
        onClick={() => saving === null && setEditing(true)}
      >
        {shown === '' ? <span className="admin-muted">{text}</span> : text}
      </button>
    )
  }

  return (
    <select
      className="admin-cell-input"
      aria-label={label}
      defaultValue={value}
      ref={openPicker}
      onChange={(event) => {
        const next = event.target.value
        close(true)
        if (next !== value) {
          setSaving(next)
          void onCommit(next).finally(() => setSaving(null))
        }
      }}
      onBlur={(event) => {
        // Closing removes the dropdown, which can fire a blur as well.
        if (event.target.isConnected) {
          close(false)
        }
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          close(true)
        }
      }}
    >
      <option value="">{nullLabel}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  )
}

function openPicker(select: HTMLSelectElement | null) {
  if (select === null) {
    return
  }
  select.focus()
  try {
    select.showPicker()
  } catch {
    // Older browsers need a second click to open the list.
  }
}
