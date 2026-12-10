/**
 * In-game item icons extracted from the Deadlock VPK (see README).
 *
 * Files live in `assets/items/<category>/<name>.webp`; an item's `icon` key is
 * `<category>/<name>`, e.g. `weapon/glass_cannon`. Vite bundles every icon
 * with a content-hashed URL, so this module is the single source of truth for
 * which keys exist.
 */

const ICON_URLS: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>('./assets/items/*/*.webp', {
      eager: true,
      query: '?url',
      import: 'default',
    }),
  ).map(([path, url]) => [
    path.replace('./assets/items/', '').replace(/\.webp$/, ''),
    url,
  ]),
)

/** Shop categories have their own colours and tooltip art in game. */
export type ItemCategory = 'weapon' | 'vitality' | 'spirit' | 'neutral'

const THEMED_CATEGORIES = new Set(['weapon', 'vitality', 'spirit'])

/** Every known icon key, sorted. */
export const ITEM_ICON_KEYS: string[] = Object.keys(ICON_URLS).sort()

/** URL of an icon, or undefined for a missing or unknown key. */
export function itemIconUrl(key: string | null | undefined): string | undefined {
  return key ? ICON_URLS[key] : undefined
}

/**
 * The colour category of an icon: its folder for weapon/vitality/spirit, and
 * `neutral` for Street Brawl, seasonal or missing icons.
 */
export function itemCategory(key: string | null | undefined): ItemCategory {
  const folder = key?.split('/')[0]
  return folder !== undefined && THEMED_CATEGORIES.has(folder)
    ? (folder as ItemCategory)
    : 'neutral'
}

/** Readable name for an icon key: `weapon/glass_cannon` -> `Glass Cannon`. */
export function itemIconLabel(key: string): string {
  const name = key.split('/').pop() ?? key
  return name
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}
