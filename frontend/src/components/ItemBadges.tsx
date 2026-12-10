import type { CSSProperties } from 'react'
import type { Item } from '../types'
import { ItemIcon } from './ItemIcon'

type ItemBadgesProps = {
  items: Item[]
  className?: string
  /** Called with the item under the pointer or focus, or null on leave. */
  onHover: (item: Item | null) => void
}

/**
 * A row of item icons. Each icon is focusable, so keyboard users can bring up
 * the same tooltip as mouse users.
 */
export function ItemBadges({ items, className, onHover }: ItemBadgesProps) {
  if (items.length === 0) {
    return null
  }
  return (
    <ul
      className={['item-badges', className].filter(Boolean).join(' ')}
      // Lets the stylesheet size the icons to fit the row.
      style={{ '--item-count': items.length } as CSSProperties}
      // Clear on leaving the whole row, not each icon, so moving through the
      // gaps between icons keeps the last item's tooltip up.
      onMouseLeave={() => onHover(null)}
    >
      {items.map((item) => (
        <li
          key={item.id}
          className="item-badges__item"
          tabIndex={0}
          aria-label={item.name}
          onMouseEnter={() => onHover(item)}
          onFocus={() => onHover(item)}
          onBlur={() => onHover(null)}
        >
          <ItemIcon item={item} />
        </li>
      ))}
    </ul>
  )
}
