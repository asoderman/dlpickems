import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { DraftedPlayer, DraftPlayer } from '../types'
import { ItemIcon } from './ItemIcon'
import { Souls } from './Souls'
import './PlayerTooltip.css'

type PlayerTooltipProps = {
  player: DraftedPlayer | DraftPlayer
  /** Real-world team name; only used when the player has a team. */
  teamName: string | undefined
  /** Positions the tooltip and decides when it is visible. */
  className: string
  /** What the price is made up of. */
  priceParts?: DraftPlayer['price_parts']
  affordable?: boolean
  /** Shown below the player's name, team and price. */
  children: ReactNode
}

/** A player's name, team and price, with room for more below. */
export function PlayerTooltip({
  player,
  teamName,
  className,
  priceParts = [],
  affordable = true,
  children,
}: PlayerTooltipProps) {
  return (
    <div className={`player-tooltip ${className}`}>
      {player.id === null ? (
        <strong>{player.name}</strong>
      ) : (
        <Link to={`/players/${player.id}`}>
          <strong>{player.name}</strong>
        </Link>
      )}
      {player.id === null ? (
        <p>
            <span>Decided once the qualifier is played</span>
            <br/>
            <br/>
            <span>The items are on the house!</span>
        </p>
      ) : player.team_id !== null ? (
        <Link to={`/teams/${player.team_id}`}>{teamName ?? 'Unknown Team'}</Link>
      ) : (
        <span>Free Agent</span>
      )}
      {player.price !== null && (
        <span>
          Price: <Souls amount={player.price} />
          {!affordable && (
            <span className="player-tooltip__warning"> Not enough souls</span>
          )}
        </span>
      )}
      {priceParts.length > 0 && (
        <dl className="price-parts">
          {priceParts.map(({ label, item_id, price }) => {
            const item = player.items.find((row) => row.id === item_id)
            return (
              <div key={item_id}>
                <dt>
                  {item === undefined ? (
                    label
                  ) : (
                    <>
                      <ItemIcon item={item} className="price-parts__icon" />
                      <span className="visually-hidden">{label}</span>
                    </>
                  )}
                </dt>
                <dd>{price === 0 ? 'FREE' : <Souls amount={price} />}</dd>
              </div>
            )
          })}
        </dl>
      )}
      {player.items.length === 0 && <span>No items</span>}
      {children}
    </div>
  )
}
