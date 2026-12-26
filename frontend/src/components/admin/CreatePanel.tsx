import type { ReactNode } from 'react'

/** A folded-away form for adding a row. Enter submits it. */
export function CreatePanel({
  title,
  disabled = false,
  onSubmit,
  children,
}: {
  title: string
  disabled?: boolean
  onSubmit: () => void
  children: ReactNode
}) {
  return (
    <details className="admin-card admin-create">
      <summary>{title}</summary>
      <form
        className="admin-row"
        onSubmit={(event) => {
          event.preventDefault()
          onSubmit()
        }}
      >
        {children}
        <button type="submit" className="admin-primary" disabled={disabled}>
          Create
        </button>
      </form>
    </details>
  )
}
