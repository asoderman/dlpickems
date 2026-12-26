import { useState } from 'react'
import { useListFetch } from '../../hooks/useFetch'
import type { Player, TeamSummary } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminTable } from './AdminTable'
import { AdminStatusMessage } from './AdminStatusMessage'
import { readError, type AdminStatus } from './error'
import { TeamDetailsForm } from './TeamDetailsForm'

/**
 * Admin tab for managing teams: pick one from a dropdown, rename it, view its
 * roster, and instantly assign free agents (players with no team) to it.
 */
export function ManageTeamsTab() {
  const teams = useListFetch<TeamSummary[]>('/teams')
  const players = useListFetch<Player[]>('/players')

  const [selectedId, setSelectedId] = useState('')
  const [name, setName] = useState('')
  const [status, setStatus] = useState<AdminStatus | null>(null)

  const [freeAgent, setFreeAgent] = useState('')
  const [assignStatus, setAssignStatus] = useState<AdminStatus | null>(null)

  const [createName, setCreateName] = useState('')
  const [createStatus, setCreateStatus] = useState<AdminStatus | null>(null)

  const allTeams = teams.data ?? []
  const allPlayers = players.data ?? []
  const selectedTeam = allTeams.find((team) => team.id === Number(selectedId))
  const roster = allPlayers.filter((player) => player.team_id === Number(selectedId))
  const freeAgents = allPlayers.filter((player) => player.team_id === null)

  function selectTeam(value: string) {
    setSelectedId(value)
    const team = allTeams.find((t) => t.id === Number(value))
    if (team !== undefined) {
      setName(team.name)
      setStatus(null)
      setAssignStatus(null)
    }
  }

  async function saveTeam() {
    if (selectedTeam === undefined) {
      return
    }
    if (name === selectedTeam.name || name === '') {
      setStatus({ kind: 'ok', text: 'No changes to save' })
      return
    }
    const response = await fetch(`/teams/${selectedTeam.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    })
    if (response.ok) {
      setStatus({ kind: 'ok', text: 'Saved' })
      await teams.reload()
    } else {
      setStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function assignFreeAgent(value: string) {
    setFreeAgent(value)
    if (selectedTeam === undefined || value === '') {
      return
    }
    const player = allPlayers.find((p) => p.id === Number(value))
    if (player === undefined) {
      return
    }
    const response = await fetch(`/players/${player.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ team_id: selectedTeam.id }),
    })
    if (response.ok) {
      setAssignStatus({ kind: 'ok', text: `Assigned ${player.name} to ${selectedTeam.name}` })
      setFreeAgent('')
      await players.reload()
    } else {
      setAssignStatus({ kind: 'error', text: await readError(response) })
    }
  }

  async function createTeam() {
    if (createName === '') {
      return
    }
    const response = await fetch('/teams', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: createName }),
    })
    if (response.ok) {
      setCreateStatus({ kind: 'ok', text: `Created ${createName}` })
      setCreateName('')
      await teams.reload()
    } else {
      setCreateStatus({ kind: 'error', text: await readError(response) })
    }
  }

  return (
    <section>
      <h2>Teams</h2>
      <AdminSelect
        label="Select team"
        value={selectedId}
        onChange={selectTeam}
        placeholder="Choose a team"
        options={allTeams.map((team) => ({ value: String(team.id), label: team.name }))}
      />
      {selectedTeam !== undefined && (
        <>
          <div className="admin-row">
            <AdminField label="Name" value={name} onChange={setName} />
            <button type="button" onClick={() => void saveTeam()}>
              Save
            </button>
          </div>
          <AdminStatusMessage status={status} />
          <TeamDetailsForm key={selectedTeam.id} teamId={selectedTeam.id} />

          <h3>Roster</h3>
          {roster.length === 0 ? (
            <p>No players assigned yet.</p>
          ) : (
            <AdminTable
              columns={[
                { header: 'Player', render: (player) => player.name },
                {
                  header: 'Account id',
                  render: (player) => player.account_id ?? '—',
                },
              ]}
              rows={roster}
              rowKey={(player) => player.id}
            />
          )}

          <h3>Assign free agent</h3>
          <AdminSelect
            label="Player without a team"
            value={freeAgent}
            onChange={assignFreeAgent}
            placeholder={
              freeAgents.length === 0 ? 'No free agents' : 'Choose a player'
            }
            options={freeAgents.map((player) => ({
              value: String(player.id),
              label: player.name,
            }))}
            disabled={freeAgents.length === 0}
          />
          <AdminStatusMessage status={assignStatus} />
        </>
      )}

      <h3>Create team</h3>
      <div className="admin-row">
        <AdminField label="Name" value={createName} onChange={setCreateName} />
        <button type="button" onClick={() => void createTeam()}>
          Create
        </button>
      </div>
      <AdminStatusMessage status={createStatus} />
    </section>
  )
}
