import { heroIconUrl } from '../heroIcons'

type HeroIconProps = {
  heroId: number | null
  name: string | null
  className?: string
}

/** A hero's portrait, or their name when there is no portrait. */
export function HeroIcon({ heroId, name, className }: HeroIconProps) {
  const url = heroIconUrl(heroId)
  const label = name ?? 'Unknown hero'
  return url !== undefined ? (
    <img src={url} alt={label} title={label} className={className} draggable={false} />
  ) : (
    label
  )
}
