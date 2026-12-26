import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { Player, PlayerPatch, TeamSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import { readError, type AdminStatus } from './error'
import { PlayerAccountList } from './PlayerAccountList'
import { fromInputTime } from './time'

/**
 * Admin tab for managing players: pick one from a dropdown, edit its name,
 * team and Steam account id, or create a new player.
 */
export function ManagePlayersTab() {
  const players = useListFetch<Player[]>('/players')
  const teams = useListFetch<TeamSummary[]>('/teams')

  const [selectedId, setSelectedId] = useState('')
  const [name, setName] = useState('')
  const [teamId, setTeamId] = useState('') // '' = no team
  const [teamSince, setTeamSince] = useState('') // '' = from now on
  // null until edited, so a save can't undo changes made in the account list.
  const [accountEdit, setAccountEdit] = useState<string | null>(null)
  const [profileUrl, setProfileUrl] = useState('')
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const [createName, setCreateName] = useState('')
  const [createTeamId, setCreateTeamId] = useState('')
  const [createAccountId, setCreateAccountId] = useState('')
  const [createStatus, setCreateStatus] = useState<AdminStatus | null>(null)

  const teamNameById = new Map((teams.data ?? []).map((team) => [team.id, team.name]))
  const teamOptions = (teams.data ?? []).map((team) => ({
    value: String(team.id),
    label: team.name,
  }))

  const selected = players.data?.find((p) => p.id === Number(selectedId))
  const accountId = accountEdit ?? String(selected?.account_id ?? '')

  function selectPlayer(value: string) {
    setSelectedId(value)
    const player = players.data?.find((p) => p.id === Number(value))
    if (player === undefined) {
      return
    }
    setName(player.name)
    setTeamId(player.team_id === null ? '' : String(player.team_id))
    setTeamSince('')
    setAccountEdit(null)
    setProfileUrl('')
    setStatus(null)
  }

  async function savePlayer() {
    const player = players.data?.find((p) => p.id === Number(selectedId))
    if (player === undefined) {
      return
    }
    const payload: PlayerPatch = {}
    if (name !== player.name) {
      payload.name = name
    }
    const nextTeamId = teamId === '' ? null : Number(teamId)
    if (nextTeamId !== player.team_id) {
      payload.team_id = nextTeamId
    }
    if (teamSince !== '') {
      payload.team_since = fromInputTime(`${teamSince}T00:00`)
    }
    // A profile URL resolves to the account id and wins over the numeric field.
    if (profileUrl.trim() !== '') {
      payload.steam_profile_url = profileUrl.trim()
    } else {
      const nextAccountId = accountId === '' ? null : Number(accountId)
      if (nextAccountId !== player.account_id) {
        payload.account_id = nextAccountId
      }
    }

    if (Object.keys(payload).length === 0) {
      setStatus({ kind: 'ok', text: 'No changes to save' })
      return
    }
    const response = await fetch(`/players/${player.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: 'Saved' })
      setProfileUrl('')
      setTeamSince('')
      await players.reload()
      setAccountEdit(null)
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function createPlayer() {
    const payload: { name: string; team_id?: number; account_id?: number } = {
      name: createName,
    }
    if (createTeamId !== '') {
      payload.team_id = Number(createTeamId)
    }
    if (createAccountId !== '') {
      payload.account_id = Number(createAccountId)
    }
    const response = await fetch('/players', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (response.ok) {
      setCreateStatus({ kind: 'ok', text: `Created ${createName}` })
      setCreateName('')
      setCreateTeamId('')
      setCreateAccountId('')
      await players.reload()
    } else {
      setCreateStatus({ kind: 'error', text: await readError(response) })
    }
  }

  return (
    <section>
      <h2>Players</h2>
      <AdminSelect
        label="Select player"
        value={selectedId}
        onChange={selectPlayer}
        placeholder="Choose a player"
        options={(players.data ?? []).map((player) => ({
          value: String(player.id),
          label:
            player.team_id === null
              ? player.name
              : `${player.name} (${teamNameById.get(player.team_id) ?? player.team_id})`,
        }))}
      />
      {selectedId !== '' && players.data !== null && (
        <div className="admin-row">
          <AdminField label="Name" value={name} onChange={setName} />
          <AdminSelect
            label="Team"
            value={teamId}
            onChange={setTeamId}
            nullLabel="(no team)"
            options={teamOptions}
          />
          <AdminField
            label="On this team since"
            type="date"
            value={teamSince}
            onChange={setTeamSince}
          />
          <AdminField
            label="Main Steam account id (id3)"
            value={accountId}
            onChange={setAccountEdit}
            type="number"
            placeholder="e.g. 907057613"
          />
          <AdminField
            label="Steam profile URL"
            value={profileUrl}
            onChange={setProfileUrl}
            placeholder="steamcommunity.com/profiles/... or /id/..."
          />
          <button type="button" onClick={() => void savePlayer()}>
            Save
          </button>
        </div>
      )}
      {selectedId !== '' && (
        <p>
          A new team counts from now on. To correct a team for matches already played,
          set the date they joined it.
        </p>
      )}
      <AdminStatusMessage status={status} />
      {selectedId !== '' && (
        <PlayerAccountList
          key={`${selectedId}:${selected?.account_id}`}
          playerId={Number(selectedId)}
          onChanged={() => void players.reload()}
        />
      )}

      <h3>Create player</h3>
      <div className="admin-row">
        <AdminField label="Name" value={createName} onChange={setCreateName} />
        <AdminSelect
          label="Team"
          value={createTeamId}
          onChange={setCreateTeamId}
          nullLabel="(no team)"
          options={teamOptions}
        />
        <AdminField
          label="Steam account id (id3)"
          value={createAccountId}
          onChange={setCreateAccountId}
          type="number"
          placeholder="e.g. 907057613"
        />
        <button type="button" onClick={() => void createPlayer()}>
          Create
        </button>
      </div>
      <AdminStatusMessage status={createStatus} />
    </section>
  )
}
