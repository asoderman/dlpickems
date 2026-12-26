import { useRef, useState } from 'react'

type InlineEditProps = {
  value: string
  /** What is being edited, for screen readers (e.g. "Name of Yoshi"). */
  label: string
  /** The cell shows the new value until this settles. */
  onCommit: (next: string) => Promise<unknown>
  type?: 'text' | 'number' | 'datetime-local'
  /** How to show the value while it isn't being edited. */
  format?: (value: string) => string
  placeholder?: string
  maxLength?: number
  /** Whether clearing the value is a change; otherwise it cancels the edit. */
  allowEmpty?: boolean
}

/**
 * A click-to-edit table cell. Enter or leaving the field saves (only when
 * changed), Escape cancels.
 */
export function InlineEdit({
  value,
  label,
  onCommit,
  type = 'text',
  format = (text) => text,
  placeholder,
  maxLength,
  allowEmpty = false,
}: InlineEditProps) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const [saving, setSaving] = useState<string | null>(null)
  // Enter and Escape remove the input, which can fire a blur as well.
  const finished = useRef(false)
  // After a keyboard edit, focus goes back to the cell.
  const [refocus, setRefocus] = useState(false)

  function start() {
    finished.current = false
    setDraft(value)
    setEditing(true)
  }

  function finish(save: boolean, byKeyboard: boolean) {
    if (finished.current) {
      return
    }
    finished.current = true
    setRefocus(byKeyboard)
    setEditing(false)
    const next = draft.trim()
    if (!save || next === value || (next === '' && !allowEmpty)) {
      return
    }
    setSaving(next)
    void onCommit(next).finally(() => setSaving(null))
  }

  if (!editing) {
    const current = saving ?? value
    const shown = current && format(current)
    return (
      <button
        type="button"
        className="admin-cell"
        aria-label={`${label}: ${shown || 'empty'}. Edit`}
        autoFocus={refocus}
        // Not `disabled`, which would drop the focus.
        aria-disabled={saving !== null}
        onClick={() => saving === null && start()}
      >
        {shown || <span className="admin-muted">{placeholder ?? '—'}</span>}
      </button>
    )
  }

  return (
    <input
      className="admin-cell-input"
      aria-label={label}
      value={draft}
      type={type}
      step={type === 'number' ? 'any' : undefined}
      autoFocus
      maxLength={maxLength}
      placeholder={placeholder}
      onFocus={(event) => event.target.select()}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => finish(true, false)}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          event.preventDefault()
          finish(true, true)
        } else if (event.key === 'Escape') {
          event.preventDefault()
          finish(false, true)
        }
      }}
    />
  )
}
