import { useState } from 'react'
import { send } from '../../api'
import { useListFetch } from '../../hooks/useFetch'
import type { Player } from '../../types'
import { AdminField } from './AdminField'
import { DeleteButton } from './DeleteButton'
import { steamAccountFields } from './steamAccount'
import type { RunAction } from './useAdminAction'
import type { PlayerAccounts } from './types'

/** A player's Steam accounts. Stats from any of them count for the player. */
export function PlayerAccountList({
  player,
  run,
  onChanged,
}: {
  player: Player
  run: RunAction
  onChanged: () => Promise<unknown>
}) {
  const url = `/players/${player.id}/accounts`
  const accounts = useListFetch<PlayerAccounts>(url)
  const [entry, setEntry] = useState('')

  const act = (work: () => Promise<unknown>, done: string) =>
    run(async () => {
      await work()
      setEntry('')
      await Promise.all([accounts.reload(), onChanged()])
    }, done)

  function add() {
    void act(() => send('POST', url, steamAccountFields(entry)), 'Account linked')
  }

  return (
    <div>
      <h3>Steam accounts</h3>
      {accounts.error !== null && <p className="error">{accounts.error}</p>}
      {accounts.data?.account_ids.length === 0 && (
        <p className="admin-hint">None linked yet.</p>
      )}
      <ul className="admin-list">
        {(accounts.data?.account_ids ?? []).map((id) => (
          <li key={id}>
            <a
              href={`https://statlocker.gg/profile/${id}`}
              target="_blank"
              rel="noreferrer"
            >
              {id}
            </a>
            {id === player.account_id ? (
              <span className="admin-badge">Main</span>
            ) : (
              <button
                type="button"
                onClick={() =>
                  void act(
                    () => send('PATCH', `/players/${player.id}`, { account_id: id }),
                    'Main account changed',
                  )
                }
              >
                Make main
              </button>
            )}
            <DeleteButton
              name={`account ${id}`}
              label="Remove"
              onDelete={() => act(() => send('DELETE', `${url}/${id}`), 'Account removed')}
            >
              Match stats it brought to {player.name} are removed too.
            </DeleteButton>
          </li>
        ))}
      </ul>
      <form
        className="admin-row"
        onSubmit={(event) => {
          event.preventDefault()
          add()
        }}
      >
        <AdminField
          label="Add account (id3 or profile URL)"
          value={entry}
          onChange={setEntry}
        />
        <button type="submit" disabled={entry.trim() === ''}>
          Add
        </button>
      </form>
    </div>
  )
}
