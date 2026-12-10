import { useState } from 'react'
import { ITEM_ICON_KEYS, itemIconLabel, itemIconUrl } from '../../itemIcons'
import { ItemIcon } from '../ItemIcon'
import './IconPicker.css'

type IconPickerProps = {
  /** Selected icon key, or null for none. */
  value: string | null
  onChange: (value: string | null) => void
  /** Item name, used for the placeholder preview. */
  name: string
}

/** Pick one of the extracted in-game item icons, with a search filter. */
export function IconPicker({ value, onChange, name }: IconPickerProps) {
  const [query, setQuery] = useState('')
  const needle = query.trim().toLowerCase().replace(/\s+/g, '_')
  const keys =
    needle === ''
      ? ITEM_ICON_KEYS
      : ITEM_ICON_KEYS.filter((key) => key.includes(needle))

  return (
    <fieldset className="icon-picker">
      <legend>Icon</legend>
      <div className="icon-picker__current">
        <ItemIcon item={{ name: name || '?', icon: value }} />
        <span>
          {value === null
            ? 'None'
            : itemIconUrl(value) === undefined
              ? `${value} (missing)`
              : `${itemIconLabel(value)} (${value})`}
        </span>
        {value !== null && (
          <button type="button" onClick={() => onChange(null)}>
            Clear
          </button>
        )}
      </div>
      <input
        type="search"
        placeholder="Search icons…"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <div className="icon-picker__grid" role="listbox" aria-label="Icons">
        {keys.map((key) => (
          <button
            key={key}
            type="button"
            role="option"
            aria-selected={key === value}
            title={`${itemIconLabel(key)} (${key})`}
            className="icon-picker__option"
            onClick={() => onChange(key)}
          >
            <ItemIcon item={{ name: key, icon: key }} />
          </button>
        ))}
        {keys.length === 0 && <span>No icons match “{query}”.</span>}
      </div>
    </fieldset>
  )
}
