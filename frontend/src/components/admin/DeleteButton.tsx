import { useId, useRef, useState, type ReactNode } from 'react'

/**
 * A button that asks in a modal before deleting. The modal closes once
 * `onDelete` settles; the caller reports how it went.
 */
export function DeleteButton({
  name,
  label = 'Delete',
  children,
  onDelete,
}: {
  /** What gets deleted, e.g. the player's name. */
  name: string
  label?: string
  /** What else is lost, shown in the modal. */
  children: ReactNode
  onDelete: () => Promise<unknown>
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [busy, setBusy] = useState(false)

  async function confirm() {
    setBusy(true)
    await onDelete()
    setBusy(false)
    dialog.current?.close()
  }

  return (
    <>
      <button
        type="button"
        className="admin-danger"
        aria-label={`${label} ${name}`}
        onClick={() => dialog.current?.showModal()}
      >
        {label}
      </button>
      <dialog
        ref={dialog}
        className="admin-dialog"
        aria-labelledby={titleId}
        // Escape: wait for a delete that is already running.
        onCancel={(event) => busy && event.preventDefault()}
        // The dialog's own box is covered by its content, so this is the backdrop.
        onClick={(event) => {
          if (event.target === event.currentTarget && !busy) {
            event.currentTarget.close()
          }
        }}
      >
        <div className="admin-dialog__content">
          <h3 id={titleId}>
            {label} {name}?
          </h3>
          <p>{children}</p>
          <div className="admin-dialog__buttons">
            {/* First, so it gets the focus when the modal opens. */}
            <button
              type="button"
              disabled={busy}
              onClick={() => dialog.current?.close()}
            >
              Cancel
            </button>
            <button
              type="button"
              className="admin-danger-solid"
              disabled={busy}
              onClick={() => void confirm()}
            >
              {busy ? 'Working…' : label}
            </button>
          </div>
        </div>
      </dialog>
    </>
  )
}
