import { useRef } from 'react'
import type { TeamSummary } from '../../types'
import { TeamLogo } from '../TeamLogo'

type LogoUploadProps = {
  team: TeamSummary
  onUpload: (file: File) => void
  onRemove: () => void
}

/** A team's logo, with buttons to upload, replace or remove it. */
export function LogoUpload({ team, onUpload, onRemove }: LogoUploadProps) {
  const input = useRef<HTMLInputElement>(null)
  const action = team.logo_url === null ? 'Upload' : 'Replace'
  return (
    <span className="admin-logo">
      <TeamLogo url={team.logo_url} className="admin-logo__image" />
      <input
        ref={input}
        type="file"
        hidden
        accept="image/png,image/jpeg,image/webp"
        aria-label={`Logo file of ${team.name}`}
        onChange={(event) => {
          const file = event.target.files?.[0]
          // So that choosing the same file again counts as a change.
          event.target.value = ''
          if (file !== undefined) {
            onUpload(file)
          }
        }}
      />
      <button
        type="button"
        aria-label={`${action} logo of ${team.name}`}
        onClick={() => input.current?.click()}
      >
        {action}
      </button>
      {team.logo_url !== null && (
        <button
          type="button"
          aria-label={`Remove logo of ${team.name}`}
          onClick={onRemove}
        >
          Remove
        </button>
      )}
    </span>
  )
}
