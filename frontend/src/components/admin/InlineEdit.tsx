import { useRef, useState } from 'react'

type InlineEditProps = {
  value: string
  onCommit: (next: string) => void
  type?: 'text' | 'number'
  placeholder?: string
}

/**
 * A structural click-to-edit value. Shows the value as a clickable element;
 * clicking swaps it for an input. Enter / blur commits (only when changed),
 * Escape cancels.
 */
export function InlineEdit({
  value,
  onCommit,
  type = 'text',
  placeholder,
}: InlineEditProps) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const committedRef = useRef(false)

  function startEditing() {
    committedRef.current = false
    setDraft(value)
    setEditing(true)
  }

  function commit() {
    if (committedRef.current) {
      return
    }
    committedRef.current = true
    const next = draft.trim()
    if (next !== value) {
      onCommit(next)
    }
    setEditing(false)
  }

  function cancel() {
    committedRef.current = true
    setDraft(value)
    setEditing(false)
  }

  if (!editing) {
    return (
      <span
        role="button"
        tabIndex={0}
        onClick={startEditing}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault()
            startEditing()
          }
        }}
      >
        {value || placeholder || '·'}
      </span>
    )
  }

  return (
    <input
      value={draft}
      type={type}
      autoFocus
      placeholder={placeholder}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          event.preventDefault()
          commit()
        } else if (event.key === 'Escape') {
          event.preventDefault()
          cancel()
        }
      }}
    />
  )
}