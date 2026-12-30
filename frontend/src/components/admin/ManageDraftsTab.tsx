import { useState } from 'react'
import { send } from '../../api'
import { MAX_TEAM_SIZE } from '../../constants'
import { formatNumber } from '../../format'
import { useListFetch } from '../../hooks/useFetch'
import type { DraftedPlayer } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { AdminToast } from './AdminToast'
import { DataTable, type DataTableColumn } from './DataTable'
import { DeleteButton } from './DeleteButton'
import { useAdminAction, type RunAction } from './useAdminAction'
import type { AdminDraft, WeekSummary } from './types'

function nameOf(draft: AdminDraft): string {
  return draft.user_name ?? `User ${draft.user_id}`
}

/** Admin tab for correcting what people drafted. */
export function ManageDraftsTab() {
  const weeks = useListFetch<WeekSummary[]>('/weeks')
  const [chosen, setChosen] = useState<number | null>(null)
  // Weeks without an id have no drafts.
  const drafted = weeks.data?.filter((row) => row.id !== null)
  const week = drafted?.find((row) => row.id === chosen) ?? drafted?.[0]

  return (
    <section>
      <h2>Drafts</h2>
      <p className="admin-hint">
        What everyone drafted, also while other users can&apos;t see it yet. Open a row to
        take players off a team or to change its souls.
      </p>
      {weeks.error !== null && <p className="error">{weeks.error}</p>}
      {drafted?.length === 0 && <p>Nobody has drafted yet.</p>}
      {drafted !== undefined && week !== undefined && (
        <>
          <div className="admin-row">
            <AdminSelect
              label="Week"
              value={String(week.id)}
              onChange={(id) => setChosen(Number(id))}
              options={drafted.map((row) => ({
                value: String(row.id),
                label: row.name,
              }))}
            />
          </div>
          {week.status === 'locked' && (
            <p className="admin-hint admin-warning">
              This week is locked: its users can&apos;t replace removed players or start
              over. If it was scored already, score it again under Weekly draft after
              removing a player.
            </p>
          )}
          <WeekDrafts key={week.id} week={week} />
        </>
      )}
    </section>
  )
}

function WeekDrafts({ week }: { week: WeekSummary }) {
  const drafts = useListFetch<AdminDraft[]>(`/drafts?week_id=${week.id}`)
  const { status, run, dismiss } = useAdminAction()
  const [search, setSearch] = useState('')
  const [open, setOpen] = useState<number | null>(null)

  // Reloads after errors too: the user may have changed the draft meanwhile.
  const change: RunAction = async (work, done) => {
    const worked = await run(work, done)
    await drafts.reload()
    return worked
  }

  const columns: DataTableColumn<AdminDraft>[] = [
    { header: 'User', value: nameOf, searchable: true, render: nameOf },
    {
      header: 'Players',
      numeric: true,
      value: (draft) => draft.players.length,
      render: (draft) => `${draft.players.length} of ${MAX_TEAM_SIZE}`,
    },
    {
      header: 'Souls',
      numeric: true,
      value: (draft) => draft.souls,
      render: (draft) => formatNumber(draft.souls),
    },
    {
      header: 'Points',
      numeric: true,
      value: (draft) => draft.score,
      render: (draft) => (draft.score === null ? '—' : formatNumber(draft.score, 2)),
    },
    {
      header: '',
      numeric: true,
      render: (draft) => (
        <DeleteButton
          name={`${nameOf(draft)}'s draft`}
          onDelete={() =>
            change(
              () => send('DELETE', `/drafts/${draft.id}`),
              `Deleted ${nameOf(draft)}'s draft`,
            )
          }
        >
          {week.status === 'locked'
            ? 'Their team and its points are lost, and they can’t draft again because this week is locked.'
            : 'Their team is lost. They start over with an empty team and the full budget.'}
        </DeleteButton>
      ),
    },
  ]

  return (
    <>
      <DataTable
        columns={columns}
        rows={drafts.data}
        error={drafts.error}
        total={drafts.data?.length ?? 0}
        rowKey={(draft) => draft.id}
        noun="drafts"
        search={search}
        onSearch={setSearch}
        openKey={open}
        onOpen={setOpen}
        renderDetail={(draft) => <DraftDetail draft={draft} change={change} />}
      />
      <AdminToast status={status} onDismiss={dismiss} />
    </>
  )
}

function DraftDetail({ draft, change }: { draft: AdminDraft; change: RunAction }) {
  const [amount, setAmount] = useState('')
  const souls = Number(amount)

  /** `back` is their price, or 0 to give nothing back. */
  function remove(player: DraftedPlayer, back: number) {
    return change(
      () =>
        send(
          'DELETE',
          `/drafts/${draft.id}/players/${player.slot_id}?reimburse=${back > 0}`,
        ),
      back === 0
        ? `Removed ${player.name}`
        : `Removed ${player.name} and gave back ${formatNumber(back)} souls`,
    )
  }

  const columns: AdminTableColumn<DraftedPlayer>[] = [
    { header: 'Player', render: (player) => player.name },
    {
      header: 'Items',
      render: (player) => player.items.map((item) => item.name).join(', ') || '—',
    },
    {
      header: 'Price',
      render: (player) =>
        player.price === null
          ? '—'
          : player.price === 0
            ? 'Free'
            : formatNumber(player.price),
    },
    {
      header: 'Take off the team',
      render: (player) => {
        const price = player.price ?? 0
        return (
          <span className="admin-actions">
            <DeleteButton
              label="Remove"
              name={player.name}
              onDelete={() => remove(player, 0)}
            >
              {nameOf(draft)} gets no souls back.
            </DeleteButton>
            {price > 0 && (
              <DeleteButton
                label="Remove and reimburse"
                name={player.name}
                onDelete={() => remove(player, price)}
              >
                {nameOf(draft)} gets the full price back: {formatNumber(price)} souls.
              </DeleteButton>
            )}
          </span>
        )
      },
    },
  ]

  return (
    <>
      {draft.autofilled && (
        <p className="admin-hint">
          This team ran out of souls and was filled at random, so it is final. Taking a
          player off lets the user continue drafting.
        </p>
      )}
      {draft.players.length === 0 ? (
        <p>No players drafted yet.</p>
      ) : (
        <AdminTable
          columns={columns}
          rows={draft.players}
          rowKey={(player) => player.slot_id}
        />
      )}
      <form
        className="admin-row"
        onSubmit={(event) => {
          event.preventDefault()
          void change(
            () => send('POST', `/drafts/${draft.id}/souls`, { amount: souls }),
            `${souls > 0 ? 'Gave' : 'Took'} ${formatNumber(Math.abs(souls))} souls`,
          ).then((worked) => worked && setAmount(''))
        }}
      >
        <AdminField
          label="Give souls (negative to take)"
          type="number"
          value={amount}
          onChange={setAmount}
        />
        <button type="submit" disabled={!Number.isInteger(souls) || souls === 0}>
          Apply
        </button>
      </form>
    </>
  )
}
