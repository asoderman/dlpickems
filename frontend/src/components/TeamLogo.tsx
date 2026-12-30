type TeamLogoProps = {
  /** Without one, nothing is shown. */
  url: string | null | undefined
  /** Replaces the default size, which follows the text beside it. */
  className?: string
}

/**
 * A real team's logo. The team's name is always shown next to it, so the image
 * itself has no alt text.
 */
export function TeamLogo({ url, className = 'team-logo' }: TeamLogoProps) {
  return url ? <img src={url} alt="" className={className} draggable={false} /> : null
}
