import { useLayoutEffect, useRef, type CSSProperties } from 'react'
import './HeroTags.css'

type HeroTagsProps = {
  /** Up to three short phrases, e.g. ['Finesse', 'Mobility', 'A cut above']. */
  tags: string[]
  /** Backer colour. Defaults to black, as in the game, or off-white on a site page. */
  color?: string
  /** Label colour. Defaults to off-white, or off-black on a site page. */
  textColor?: string
  /** Size relative to the game's (1 = 30px text). */
  scale?: number
  className?: string
}

/**
 * The tilted, "grooving" tag labels shown under a hero's name on Deadlock's
 * hero select screen. Each tag sits on a coloured backer that snaps to a new
 * angle every half second.
 */
export function HeroTags({ tags, color, textColor, scale, className }: HeroTagsProps) {
  const style = {
    ...(color !== undefined && { '--hero-tag-color': color }),
    ...(textColor !== undefined && { '--hero-tag-text': textColor }),
    ...(scale !== undefined && { '--hero-tag-scale': scale }),
  } as CSSProperties

  return (
    <ul className={['hero-tags', className].filter(Boolean).join(' ')} style={style}>
      {tags.slice(0, 3).map((tag, i) => (
        <li key={i} className={`hero-tags__tag hero-tags__tag--${i + 1}`}>
          <span className="hero-tags__backer" aria-hidden="true" />
          <ShrinkLabel text={tag} scale={scale} />
        </li>
      ))}
    </ul>
  )
}

/**
 * Panorama's `text-overflow: shrink`: scales the font down until the text
 * fits the label's max-width, instead of cutting it off.
 */
function ShrinkLabel({ text, scale }: { text: string; scale?: number }) {
  const ref = useRef<HTMLSpanElement>(null)

  useLayoutEffect(() => {
    const el = ref.current
    if (el === null) {
      return
    }
    const fit = () => {
      el.style.fontSize = ''
      if (el.scrollWidth > el.clientWidth) {
        // Only the text scales, so compare widths without the padding.
        const style = getComputedStyle(el)
        const padding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight)
        const scale = (el.clientWidth - padding) / (el.scrollWidth - padding)
        el.style.fontSize = `${Math.floor(parseFloat(style.fontSize) * scale)}px`
      }
    }
    fit()
    // Measure again once the web font arrives: the fallback has other widths.
    let live = true
    document.fonts.ready.then(() => live && fit())
    return () => {
      live = false
    }
  }, [text, scale])

  return (
    <span ref={ref} className="hero-tags__label">
      {text}
    </span>
  )
}
