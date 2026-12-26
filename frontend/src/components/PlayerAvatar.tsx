import { useState } from 'react'
import { Placeholder } from './Placeholder'

type PlayerAvatarProps = {
  player: { id: number; name: string }
  className: string
}

/**
 * A player's Steam avatar, with their initials until it loads or when they have
 * none. The name is always shown or announced next to it, so the image itself
 * has no alt text.
 */
export function PlayerAvatar({ player, className }: PlayerAvatarProps) {
  // Remembered by player, so a different player starts over.
  const [loadedId, setLoadedId] = useState<number | null>(null)
  const [failedId, setFailedId] = useState<number | null>(null)
  const loaded = loadedId === player.id
  return (
    <>
      {!loaded && <Placeholder text={player.name} className={className} />}
      {failedId !== player.id && (
        <img
          key={player.id}
          src={`/api/players/${player.id}/avatar`}
          alt=""
          className={className}
          // Hidden images still load.
          style={loaded ? undefined : { display: 'none' }}
          draggable={false}
          onLoad={() => setLoadedId(player.id)}
          onError={() => setFailedId(player.id)}
        />
      )}
    </>
  )
}
