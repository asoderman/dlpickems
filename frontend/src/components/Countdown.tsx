import { useEffect, useRef } from 'react'
import { formatDateTime } from '../format'
import { useNow } from '../hooks/useNow'
import type { DraftInfo } from '../types'
import { EasternTime } from './EasternTime'
import { HeroTags } from './HeroTags'
import './Countdown.css'

const RETRY_MS = 15_000

type CountdownProps = {
  week: NonNullable<DraftInfo['week']>
  /** Called when teams lock while the page is open. */
  onLocked?: () => void
  scale?: number
}

/**
 * Days, hours, minutes and seconds until the first region plays, then until teams lock,
 * as one in-game hero tag.
 */
export function Countdown({ week, onLocked, scale = 1 }: CountdownProps) {
  const now = useNow()
  const starts = Date.parse(week.starts_at)
  const locks = Date.parse(week.locks_at)
  const started = now >= starts
  const locked = now >= locks

  // Their clock may be ahead of the server's: ask again now and then, not at once.
  const attempt =
    locked && week.status !== 'locked' ? Math.floor((now - locks) / RETRY_MS) : null
  const callback = useRef(onLocked)
  useEffect(() => {
    callback.current = onLocked
  })
  useEffect(() => {
    if (attempt !== null) {
      callback.current?.()
    }
  }, [attempt])

  if (locked) {
    return (
      <div className="countdown">
        <p className="countdown__label">Night Shift has started</p>
        <p className="countdown__lock">Teams are locked</p>
      </div>
    )
  }

  const seconds = Math.max(0, Math.ceil(((started ? locks : starts) - now) / 1000))
  const time = [
    `${Math.floor(seconds / 86_400)}D`,
    `${Math.floor(seconds / 3600) % 24}H`,
    `${Math.floor(seconds / 60) % 60}M`,
    `${seconds % 60}S`,
  ]
    .map((part) => part.padStart(3, '0'))
    .join(' ')
  const label = started ? 'Teams lock in' : 'Night Shift starts in'

  return (
    <div className="countdown">
      <p className="countdown__label">{label}</p>
      <div role="timer" aria-label={`${label} ${time}`}>
        <div aria-hidden="true">
          <HeroTags tags={[time]} scale={scale} className="countdown__tags" />
        </div>
      </div>
      <p className="countdown__lock">
        <EasternTime iso={week.locks_at}>
          Teams lock {formatDateTime(week.locks_at)}
        </EasternTime>
      </p>
    </div>
  )
}
