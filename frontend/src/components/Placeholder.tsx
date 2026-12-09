import type { CSSProperties } from 'react'

type PlaceholderProps = {
  text: string
  width?: number
  height?: number
  /** When set, this class styles the box and width/height are ignored. */
  className?: string
}

/**
 * Temporary image placeholder until we have a real image source.
 * Renders a plain box with the item's initials.
 */
export function Placeholder({
  text,
  width = 64,
  height = 64,
  className,
}: PlaceholderProps) {
  const style: CSSProperties | undefined =
    className === undefined
      ? { width, height, display: 'grid', placeItems: 'center', background: '#ddd' }
      : undefined

  return (
    <div
      role="img"
      aria-label={`${text} placeholder`}
      className={className}
      style={style}
    >
      {text.slice(0, 2).toUpperCase()}
    </div>
  )
}