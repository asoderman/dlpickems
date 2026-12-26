/**
 * In-game hero portraits (see README), stored as `assets/heroes/<hero id>.webp`.
 * `no-inline` keeps these small files out of the JS bundle, so only the heroes
 * on screen are downloaded.
 */
const ICON_URLS = import.meta.glob<string>('./assets/heroes/*.webp', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
})

/** URL of a hero's portrait, or undefined for a missing or unknown hero. */
export function heroIconUrl(heroId: number | null): string | undefined {
  return ICON_URLS[`./assets/heroes/${heroId}.webp`]
}
