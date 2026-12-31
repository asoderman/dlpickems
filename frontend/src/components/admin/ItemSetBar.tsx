import { useRef, useState } from 'react'
import { apiFetch, send } from '../../api'
import type { Item } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { DeleteButton } from './DeleteButton'
import { InlineEdit } from './InlineEdit'
import { freeName, parseItemSetFile, toItemSetFile } from './itemSet'
import type { ItemSet, ItemSetFile } from './types'
import type { RunAction } from './useAdminAction'

type ItemSetBarProps = {
  sets: ItemSet[]
  /** The set whose items are listed below. */
  shown: ItemSet
  run: RunAction
  onShow: (id: number) => void
  onChanged: () => Promise<unknown>
}

/** A set about to be added, whose name can still be changed. */
type NewSet = { from: string; name: string; items: ItemSetFile['items'] }

async function toFile(set: ItemSet): Promise<ItemSetFile> {
  const response = await apiFetch(`/item-sets/${set.id}/items`)
  if (!response.ok) {
    throw new Error(`Could not load the items of ${set.name}`)
  }
  return toItemSetFile(set.name, (await response.json()) as Item[])
}

function download(file: ItemSetFile) {
  const json = `${JSON.stringify(file, null, 2)}\n`
  const url = URL.createObjectURL(new Blob([json], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${file.name.replace(/[^\p{L}\p{N}]+/gu, '-')}.json`
  link.click()
  // Some browsers only start the download after this.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function count(items: number): string {
  return `${items} ${items === 1 ? 'item' : 'items'}`
}

/** Choose the set to edit, make it active, and add, export or delete sets. */
export function ItemSetBar({ sets, shown, run, onShow, onChanged }: ItemSetBarProps) {
  const input = useRef<HTMLInputElement>(null)
  const [newSet, setNewSet] = useState<NewSet | null>(null)
  const [busy, setBusy] = useState(false)

  const start = (from: string, name: string, items: NewSet['items']) =>
    setNewSet({
      from,
      items,
      name: freeName(
        name,
        sets.map((set) => set.name),
      ),
    })

  async function openFile(file: File) {
    await run(async () => {
      const read = parseItemSetFile(await file.text(), file.name)
      start(file.name, read.name, read.items)
    }, `Read ${file.name}. Choose a name to import it`)
  }

  const copy = () =>
    run(async () => {
      start(shown.name, shown.name, (await toFile(shown)).items)
    }, `Choose a name for the copy of ${shown.name}`)

  async function add({ name, items }: NewSet) {
    setBusy(true)
    await run(async () => {
      const created = await send<ItemSet>('POST', '/item-sets', {
        name: name.trim(),
        items,
      })
      setNewSet(null)
      await onChanged()
      onShow(created.id)
    }, `Added ${name.trim()}. It isn't active yet`)
    setBusy(false)
  }

  return (
    <div className="admin-card">
      <div className="admin-row">
        <AdminSelect
          label="Item set"
          value={String(shown.id)}
          onChange={(id) => onShow(Number(id))}
          options={sets.map((set) => ({
            value: String(set.id),
            label: `${set.name} (${count(set.size)}${set.is_active ? ', active' : ''})`,
          }))}
        />
        {shown.is_active ? (
          <span className="admin-badge admin-badge--ready">Active</span>
        ) : (
          <button
            type="button"
            className="admin-primary"
            disabled={shown.size === 0}
            onClick={() =>
              void run(async () => {
                await send('POST', `/item-sets/${shown.id}/activate`)
                await onChanged()
              }, `${shown.name} is now the active set`)
            }
          >
            Make active
          </button>
        )}
        <button
          type="button"
          onClick={() =>
            void run(async () => download(await toFile(shown)), `Exported ${shown.name}`)
          }
        >
          Export
        </button>
        <button type="button" onClick={() => void copy()}>
          Copy
        </button>
        {!shown.is_active && (
          <DeleteButton
            name={shown.name}
            onDelete={() =>
              run(async () => {
                await send('DELETE', `/item-sets/${shown.id}`)
                await onChanged()
              }, `Deleted ${shown.name}`)
            }
          >
            This deletes its {count(shown.size)}, also from every player who was drafted
            with one. This can&apos;t be undone.
          </DeleteButton>
        )}
      </div>
      <p>
        Name:{' '}
        <InlineEdit
          key={shown.id}
          label={`Name of set ${shown.name}`}
          value={shown.name}
          maxLength={64}
          onCommit={(name) =>
            run(async () => {
              await send('PATCH', `/item-sets/${shown.id}`, { name })
              await onChanged()
            }, `Saved ${name}`)
          }
        />
      </p>

      <h3>Add a set</h3>
      {newSet === null ? (
        <div className="admin-row">
          <input
            ref={input}
            type="file"
            hidden
            accept="application/json,.json"
            aria-label="Item set file"
            onChange={(event) => {
              const file = event.target.files?.[0]
              // So that choosing the same file again counts as a change.
              event.target.value = ''
              if (file !== undefined) {
                void openFile(file)
              }
            }}
          />
          <button type="button" onClick={() => input.current?.click()}>
            Import from file…
          </button>
          <button type="button" onClick={() => start('', 'New set', [])}>
            Empty set
          </button>
        </div>
      ) : (
        <form
          className="admin-row"
          onSubmit={(event) => {
            event.preventDefault()
            void add(newSet)
          }}
        >
          <AdminField
            label={
              newSet.from === ''
                ? 'Name of the empty set'
                : `Name of the set with ${count(newSet.items.length)} from ${newSet.from}`
            }
            value={newSet.name}
            onChange={(name) => setNewSet({ ...newSet, name })}
            maxLength={64}
          />
          <button
            type="submit"
            className="admin-primary"
            disabled={busy || newSet.name.trim() === ''}
          >
            {busy ? 'Adding…' : 'Add set'}
          </button>
          <button type="button" disabled={busy} onClick={() => setNewSet(null)}>
            Cancel
          </button>
        </form>
      )}
    </div>
  )
}
