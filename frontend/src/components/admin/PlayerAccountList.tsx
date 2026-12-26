import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { PlayerAccounts } from '../../types'
import { AdminField } from './AdminField'
import { AdminStatusMessage } from './AdminStatusMessage'
import type { AdminStatus } from './error'
import { errorStatus, send } from './request'

/** A player's Steam accounts. Stats from any of them count for the player. */
export function PlayerAccountList({
  playerId,
  onChanged,
}: {
  playerId: number
  onChanged: () => void
}) {
  const url = `/players/${playerId}/accounts`
  const accounts = useListFetch<PlayerAccounts>(url)
  const [entry, setEntry] = useState('')
  const [status, setStatus] = useState<AdminStatus | null>(null)

  async function act(work: Promise<unknown>, done: string) {
    try {
      await work
      setStatus({ kind: 'ok', text: done })
      setEntry('')
      await accounts.reload()
      onChanged()
    } catch (error) {
      setStatus(errorStatus(error))
    }
  }

  function add() {
    const value = entry.trim()
    const payload = /^\d+$/.test(value)
      ? { account_id: Number(value) }
      : { steam_profile_url: value }
    void act(send('POST', url, payload), 'Account linked')
  }

  return (
    <>
      <h3>Steam accounts</h3>
      <ul>
        {(accounts.data?.account_ids ?? []).map((id, index) => (
          <li key={id}>
            {id}
            {index === 0 && ' (main)'}{' '}
            <button
              type="button"
              onClick={() => void act(send('DELETE', `${url}/${id}`), 'Account removed')}
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      <div className="admin-row">
        <AdminField
          label="Add account (id3 or profile URL)"
          value={entry}
          onChange={setEntry}
        />
        <button type="button" disabled={entry.trim() === ''} onClick={add}>
          Add
        </button>
      </div>
      <AdminStatusMessage status={status} />
    </>
  )
}
