import type { ReactNode } from 'react'
import { formatEasternTime } from '../format'
import './EasternTime.css'

type EasternTimeProps = {
  iso: string
  /** Text with the time in the visitor's own zone. */
  children: ReactNode
}

/** Shows the Eastern time when its text is hovered or focused. */
export function EasternTime({ iso, children }: EasternTimeProps) {
  return (
    <span className="eastern-time" tabIndex={0}>
      {children}
      <span className="eastern-time__tooltip" role="tooltip">
        {formatEasternTime(iso)}
      </span>
    </span>
  )
}
