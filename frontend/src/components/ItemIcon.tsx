import { itemCategory, itemIconUrl } from '../itemIcons'
import type { Item } from '../types'
import './ItemIcon.css'

type ItemIconProps = {
  item: Pick<Item, 'name' | 'icon'>
  className?: string
}

/**
 * An item's in-game icon on its category-coloured tile, or the item's
 * initials when it has no (known) icon.
 */
export function ItemIcon({ item, className }: ItemIconProps) {
  const url = itemIconUrl(item.icon)
  const classes = ['item-icon', className].filter(Boolean).join(' ')
  return (
    <span className={classes} data-category={itemCategory(item.icon)}>
      {url !== undefined ? (
        <img src={url} alt="" draggable={false} />
      ) : (
        <span className="item-icon__initials" aria-hidden="true">
          {item.name.slice(0, 2).toUpperCase()}
        </span>
      )}
    </span>
  )
}
