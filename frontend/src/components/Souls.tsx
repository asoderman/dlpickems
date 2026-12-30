import { formatNumber } from '../format'
import './Souls.css'

/** An amount of souls with the in-game icon, as prices read in the game. */
export function Souls({ amount }: { amount: number }) {
  return (
    <span className="souls">
      <span className="souls__icon" aria-hidden="true" />
      {formatNumber(amount)}
      <span className="visually-hidden"> souls</span>
    </span>
  )
}
