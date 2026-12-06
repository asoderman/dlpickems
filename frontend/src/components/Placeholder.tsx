import type { CSSProperties } from 'react'

type PlaceholderProps = {
  text: string
  width?: number
  height?: number
}

/**
 * Temporary image placeholder until we have a real image source.
 * Renders a plain box with the item's initials.
 */
export function Placeholder({ text, width = 64, height = 64 }: PlaceholderProps) {
  const style: CSSProperties = {
    width,
    height,
    display: 'grid',
    placeItems: 'center',
    background: '#ddd',
  }

  return (
    <div role="img" aria-label={`${text} placeholder`} style={style}>
      {text.slice(0, 2).toUpperCase()}
    </div>
  )
}