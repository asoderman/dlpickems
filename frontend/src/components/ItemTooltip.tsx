import { describeEffect, formatPoints } from '../itemEffects'
import { itemCategory } from '../itemIcons'
import type { Item, ScoringScheme } from '../types'
import { ItemIcon } from './ItemIcon'
import './ItemTooltip.css'

type ItemTooltipProps = {
  item: Item
  /** Scheme whose point values are shown; without one only modifiers show. */
  scheme: ScoringScheme | null
}

/**
 * An item's scoring effects, styled after the game's item tooltip
 * (panorama/layout/tooltips/citadel_tooltip_mod_details): category header with
 * the item name, a "Passive" section with the description, and a stats box
 * with the headline effect on the left and every stat's points on the right.
 */
export function ItemTooltip({ item, scheme }: ItemTooltipProps) {
  const effects = item.effects.map((effect) => describeEffect(effect, scheme))
  const headline = effects.find(
    (e) => e.multiplierText !== null || e.addText !== null,
  )

  return (
    <div className="item-tooltip" data-category={itemCategory(item.icon)}>
      <div className="item-tooltip__header">
        <ItemIcon item={item} className="item-tooltip__icon" />
        <span className="item-tooltip__name">{item.name}</span>
      </div>

      <div className="item-tooltip__body">
        <div className="item-tooltip__section-header">Passive</div>
        <div className="item-tooltip__section">
          {item.description !== '' && (
            <p className="item-tooltip__description">{item.description}</p>
          )}
          {effects.length === 0 ? (
            <p className="item-tooltip__description">
              No effect on scoring.
            </p>
          ) : (
            <div className="item-tooltip__stats">
              {headline !== undefined && (
                <div className="item-tooltip__important">
                  <span
                    className="item-tooltip__important-value"
                    data-direction={headline.direction}
                  >
                    {headline.multiplierText ?? headline.addText}
                  </span>
                  <span className="item-tooltip__important-type">
                    {headline.label}
                  </span>
                  <span className="item-tooltip__important-label">
                    {headline.multiplierText !== null
                      ? 'Points'
                      : `per ${headline.unit}`}
                  </span>
                </div>
              )}
              <ul className="item-tooltip__lines">
                {effects.map((e) => (
                  <li key={e.stat} className="item-tooltip__line">
                    {e.base !== null && e.effective !== null ? (
                      <>
                        <span
                          className="item-tooltip__value"
                          data-direction={e.direction}
                        >
                          {formatPoints(e.base)} → {formatPoints(e.effective)}
                        </span>{' '}
                        <span className="item-tooltip__stat-name">
                          pts per {e.unit}
                        </span>
                      </>
                    ) : (
                      <>
                        <span
                          className="item-tooltip__value"
                          data-direction={e.direction}
                        >
                          {[e.multiplierText, e.addText]
                            .filter(Boolean)
                            .join(' ')}
                        </span>{' '}
                        <span className="item-tooltip__stat-name">
                          {e.label} points
                        </span>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {scheme !== null && (
          <p className="item-tooltip__footer">
            Points under the “{scheme.name}” scoring scheme
          </p>
        )}
      </div>
    </div>
  )
}
