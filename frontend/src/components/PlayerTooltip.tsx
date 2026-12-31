import type { ReactNode, Ref } from 'react'
import { Link } from 'react-router-dom'
import type { DraftedPlayer, DraftPlayer, TeamWithRegion } from '../types'
import { ItemIcon } from './ItemIcon'
import { Souls } from './Souls'
import { TeamLogo } from './TeamLogo'
import './PlayerTooltip.css'

type PlayerTooltipProps = {
  ref?: Ref<HTMLDivElement>
  player: DraftedPlayer | DraftPlayer
  /** Real-world team; only used when the player has one. */
  team: TeamWithRegion | undefined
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
  ref,
  player,
  team,
  className,
  priceParts = [],
  affordable = true,
  children,
}: PlayerTooltipProps) {
  const region = team?.region ?? player.qualifier_region
  return (
    <div ref={ref} className={`player-tooltip ${className}`}>
      {region !== null && (
        <span className="player-tooltip__region">
          <span className="visually-hidden">Region: </span>
          {region}
        </span>
      )}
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
        <Link to={`/teams/${player.team_id}`}>
          <TeamLogo url={team?.logo_url} />
          {team?.name ?? 'Unknown Team'}
        </Link>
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
