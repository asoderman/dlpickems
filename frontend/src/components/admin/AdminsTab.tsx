import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import { useSession } from '../../hooks/useSession'
import type { UserSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminTable, type AdminTableColumn } from './AdminTable'
import { AdminToast } from './AdminToast'
import { DeleteButton } from './DeleteButton'
import { send } from './request'
import { useAdminAction } from './useAdminAction'

/** Admin tab for choosing who else is an admin, by Steam account. */
export function AdminsTab() {
  const admins = useListFetch<UserSummary[]>('/admins')
  const { user } = useSession()
  const { status, run, dismiss } = useAdminAction()
  const [entry, setEntry] = useState('')

  const add = () =>
    run(async () => {
      await send('POST', '/admins', { steam: entry.trim() })
      setEntry('')
      await admins.reload()
    }, 'Admin added')

  async function remove(admin: UserSummary) {
    const removed = await run(
      () => send('DELETE', `/admins/${admin.id}`),
      `${nameOf(admin)} is no longer an admin`,
    )
    if (!removed) {
      return
    }
    if (admin.id === user?.id) {
      // This page is no longer theirs to see.
      window.location.assign('/')
    } else {
      await admins.reload()
    }
  }

  const columns: AdminTableColumn<UserSummary>[] = [
    {
      header: 'Name',
      render: (admin) => (
        <>
          {admin.display_name ?? <span className="admin-muted">Unknown name</span>}{' '}
          {admin.id === user?.id && <span className="admin-badge">You</span>}
        </>
      ),
    },
    {
      header: 'Steam ID',
      render: (admin) => (
        <a
          href={`https://steamcommunity.com/profiles/${admin.steam_id}`}
          target="_blank"
          rel="noreferrer"
        >
          {admin.steam_id}
        </a>
      ),
    },
    {
      header: '',
      render: (admin) => (
        <DeleteButton
          name={nameOf(admin)}
          label="Remove"
          onDelete={() => remove(admin)}
        >
          They lose admin access at once, but keep their account and teams.
        </DeleteButton>
      ),
    },
  ]

  return (
    <section>
      <h2>Admins</h2>
      <p className="admin-hint">
        Admins can change everything here, including this list. Someone who has never
        signed in can be added too: they are an admin from their first sign-in.
      </p>
      <form
        className="admin-card admin-row"
        onSubmit={(event) => {
          event.preventDefault()
          void add()
        }}
      >
        <AdminField
          label="17-digit Steam ID or profile URL"
          value={entry}
          onChange={setEntry}
          maxLength={200}
        />
        <button type="submit" className="admin-primary" disabled={entry.trim() === ''}>
          Add admin
        </button>
      </form>
      {admins.error !== null && <p className="error">{admins.error}</p>}
      {admins.data !== null && (
        <AdminTable columns={columns} rows={admins.data} rowKey={(admin) => admin.id} />
      )}
      <AdminToast status={status} onDismiss={dismiss} />
    </section>
  )
}

function nameOf(admin: UserSummary): string {
  return admin.display_name ?? admin.steam_id
}
