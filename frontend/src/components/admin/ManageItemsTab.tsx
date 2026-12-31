import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import { formatNumber } from '../../format'
import { summarizeEffect } from '../../itemEffects'
import type { Item } from '../../types'
import { ItemIcon } from '../ItemIcon'
import { AdminField } from './AdminField'
import { AdminToast } from './AdminToast'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { InlineEdit } from './InlineEdit'
import { ItemSetBar } from './ItemSetBar'
import { ItemForm, type ItemDraft } from './ItemForm'
import { averagePoints, itemValue, signedPoints } from './itemValue'
import { STAT_OPTIONS } from './stats'
import { useAdminAction, type RunAction } from './useAdminAction'
import type { Balance, ItemCreate, ItemSet } from './types'

/** Admin tab for item sets: choose, import and switch between them, and edit one. */
export function ManageItemsTab() {
  const sets = useListFetch<ItemSet[]>('/item-sets')
  const { status, run, dismiss } = useAdminAction()
  // Null until another set than the active one is chosen.
  const [chosenId, setChosenId] = useState<number | null>(null)
  const shown =
    sets.data?.find((set) => set.id === chosenId) ??
    sets.data?.find((set) => set.is_active) ??
    sets.data?.[0]

  return (
    <section>
      <h2>Items</h2>
      <p className="admin-hint">
        The draft and the demo offer items from the active set. After switching, players
        who were already drafted or on offer keep the items they have.
      </p>
      {sets.error !== null && <p className="error">{sets.error}</p>}
      {sets.data !== null && shown !== undefined && (
        <>
          <ItemSetBar
            sets={sets.data}
            shown={shown}
            run={run}
            onShow={setChosenId}
            onChanged={sets.reload}
          />
          <ItemsOfSet key={shown.id} set={shown} run={run} onChanged={sets.reload} />
        </>
      )}
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}

type ItemsOfSetProps = {
  set: ItemSet
  run: RunAction
  /** After items were added or deleted. */
  onChanged: () => Promise<unknown>
}

/**
 * The items of one set: edit names and descriptions in place, and open a row for its
 * icon, price and effects.
 */
function ItemsOfSet({ set, run, onChanged }: ItemsOfSetProps) {
  const items = useListFetch<Item[]>(`/item-sets/${set.id}/items`)
  // Averages to judge items by. The list works without them.
  const balance = useListFetch<Balance>('/scores/balance')
  const valueOf = (item: Pick<Item, 'effects' | 'price'> & { id?: number }) =>
    balance.data === null || balance.data.games === 0 || items.data === null
      ? null
      : itemValue(item, items.data, balance.data)

  const [search, setSearch] = useState('')
  const [stat, setStat] = useState('')
  const [openId, setOpenId] = useState<number | null>(null)

  const [createName, setCreateName] = useState('')
  const [createDescription, setCreateDescription] = useState('')
  // Remounts the new-item form to clear it.
  const [created, setCreated] = useState(0)

  const patch = (item: Item, changes: Partial<ItemCreate>) =>
    run(async () => {
      await send('PATCH', `/items/${item.id}`, changes)
      await items.reload()
    }, `Saved ${changes.name ?? item.name}`)

  function create(draft: ItemDraft) {
    const name = createName.trim()
    void run(async () => {
      await send('POST', '/items', {
        name,
        description: createDescription.trim(),
        ...draft,
        item_set_id: set.id,
      })
      setCreateName('')
      setCreateDescription('')
      setCreated((count) => count + 1)
      await Promise.all([items.reload(), onChanged()])
    }, `Created ${name}`)
  }

  const columns: DataTableColumn<Item>[] = [
    { header: 'Icon', render: (item) => <ItemIcon item={item} /> },
    {
      header: 'Name',
      value: (item) => item.name,
      searchable: true,
      render: (item) => (
        <InlineEdit
          label={`Name of ${item.name}`}
          value={item.name}
          maxLength={64}
          onCommit={(name) => patch(item, { name })}
        />
      ),
    },
    {
      header: 'Description',
      value: (item) => item.description,
      searchable: true,
      render: (item) => (
        <InlineEdit
          label={`Description of ${item.name}`}
          value={item.description}
          placeholder="Add description"
          allowEmpty
          onCommit={(description) => patch(item, { description })}
        />
      ),
    },
    {
      header: 'Effects',
      value: (item) => item.effects.map(summarizeEffect).join('; '),
      searchable: true,
      render: (item) => item.effects.map(summarizeEffect).join('; ') || '—',
    },
    {
      header: 'Price',
      numeric: true,
      value: (item) => item.price,
      render: (item) => formatNumber(item.price),
    },
    {
      header: 'Points / game',
      numeric: true,
      value: (item) => valueOf(item)?.perGame ?? null,
      render: (item) => signedPoints(valueOf(item)?.perGame ?? 0),
    },
    {
      header: 'Per 800 souls',
      numeric: true,
      value: (item) => valueOf(item)?.perTier ?? null,
      render: (item) => signedPoints(valueOf(item)?.perTier ?? 0),
    },
    {
      header: 'Balance',
      hint: 'Calculated by averaging the stats of all imported matches.',
      value: (item) => valueOf(item)?.warning ?? null,
      render: (item) => (
        <span className="admin-warning">{valueOf(item)?.warning}</span>
      ),
    },
    {
      header: '',
      numeric: true,
      render: (item) => (
        <DeleteButton
          name={item.name}
          onDelete={() =>
            run(async () => {
              await send('DELETE', `/items/${item.id}`)
              setOpenId(null)
              await Promise.all([items.reload(), onChanged()])
            }, `Deleted ${item.name}`)
          }
        >
          This also removes it from every drafted player who has it. This can&apos;t be
          undone.
        </DeleteButton>
      ),
    },
  ]

  return (
    <>
      <p className="admin-hint">
        Click a name or description to edit it, or open a row for its icon, price and effects.
      </p>
      {balance.data !== null && balance.data.games > 0 && (
        <p className="admin-hint">
          Points / game is what an item adds for an average player, who scores{' '}
          {averagePoints(balance.data).toFixed(1)} without items, going by{' '}
          {formatNumber(balance.data.games)} player games. The balance column points out
          items worth over 3 times more or less for their price than is typical.
        </p>
      )}

      <details className="admin-card admin-create">
        <summary>New item</summary>
        <div className="admin-row">
          <AdminField
            label="Name"
            value={createName}
            onChange={setCreateName}
            maxLength={64}
          />
          <AdminField
            label="Description"
            value={createDescription}
            onChange={setCreateDescription}
          />
        </div>
        <ItemForm
          key={created}
          name={createName}
          submitLabel="Create"
          disabled={createName.trim() === ''}
          valueOf={valueOf}
          onSubmit={create}
        />
      </details>

      <DataTable
        columns={columns}
        rows={
          items.data?.filter(
            (item) => stat === '' || item.effects.some((effect) => effect.stat === stat),
          ) ?? null
        }
        error={items.error}
        total={items.data?.length ?? 0}
        rowKey={(item) => item.id}
        noun="items"
        search={search}
        onSearch={setSearch}
        filters={
          <select
            aria-label="Filter by stat"
            value={stat}
            onChange={(event) => setStat(event.target.value)}
          >
            <option value="">All stats</option>
            {STAT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        }
        openKey={openId}
        onOpen={setOpenId}
        renderDetail={(item) => (
          <ItemForm
            item={item}
            name={item.name}
            submitLabel="Save"
            valueOf={(draft) => valueOf({ ...draft, id: item.id })}
            onSubmit={(draft) => void patch(item, draft)}
          />
        )}
      />
    </>
  )
}
