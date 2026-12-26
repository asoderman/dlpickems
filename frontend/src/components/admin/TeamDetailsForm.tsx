import { useState } from 'react'
import { useFetch } from '../../hooks/useFetch'
import type { Region, TeamDetails } from '../../types'
import { AdminField } from './AdminField'
import { AdminSelect } from './AdminSelect'
import { AdminStatusMessage } from './AdminStatusMessage'
import type { AdminStatus } from './error'
import { REGION_OPTIONS } from './regions'
import { errorStatus, send } from './request'

/**
 * A team's region and Deadfrag page. The region decides which event a match
 * belongs to when two regions play at the same time.
 */
export function TeamDetailsForm({ teamId }: { teamId: number }) {
  const { data, error } = useFetch<TeamDetails>(`/teams/${teamId}/details`)
  if (data === null) {
    return error === null ? null : <p className="error">{error}</p>
  }
  return <DetailsForm teamId={teamId} initial={data} />
}

function DetailsForm({ teamId, initial }: { teamId: number; initial: TeamDetails }) {
  const [region, setRegion] = useState<string>(initial.region ?? '')
  const [link, setLink] = useState(initial.deadfrag_url ?? '')
  const [status, setStatus] = useState<AdminStatus | null>(null)

  async function save() {
    try {
      await send('PUT', `/teams/${teamId}/details`, {
        region: region === '' ? null : (region as Region),
        deadfrag_url: link.trim() === '' ? null : link.trim(),
      })
      setStatus({ kind: 'ok', text: 'Saved' })
    } catch (error) {
      setStatus(errorStatus(error))
    }
  }

  return (
    <>
      <div className="admin-row">
        <AdminSelect
          label="Region"
          value={region}
          onChange={setRegion}
          nullLabel="(not set)"
          options={REGION_OPTIONS}
        />
        <AdminField
          label="Deadfrag page"
          value={link}
          onChange={setLink}
          placeholder="https://www.deadfrag.com/teams/..."
        />
        <button type="button" onClick={() => void save()}>
          Save details
        </button>
      </div>
      <AdminStatusMessage status={status} />
    </>
  )
}
