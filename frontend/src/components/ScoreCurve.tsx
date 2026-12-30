import { useId, useMemo, useState } from 'react'
import { axisTicks, distribute, shareBelow } from '../distribution'
import { formatNumber, formatPercentile } from '../format'
import './ScoreCurve.css'

/** With more, the marks would run together. */
const MAX_MARKS = 60

type ScoreCurveProps = {
  score: number
  /** Whose score it is, e.g. "You". */
  name: string
  /** What everyone else got. */
  others: number[]
  /** Who they are, e.g. "other drafts". */
  comparedWith: string
}

/** Everyone else's scores as a curve, with this score on it. */
export function ScoreCurve({ score, name, others, comparedWith }: ScoreCurveProps) {
  const clipId = useId()
  const spread = useMemo(() => distribute(others, score), [others, score])
  // The score the reader points at, if any.
  const [pointed, setPointed] = useState<number | null>(null)
  if (spread === null) {
    return null
  }

  const { min, max, curve, heightAt } = spread
  const x = (value: number) => ((value - min) / (max - min)) * 100
  const y = (height: number) => 100 - height * 94
  const line = curve
    .map((point) => `${x(point.score).toFixed(2)},${y(point.height).toFixed(2)}`)
    .join(' L')
  const area = `M0,100 L${line} L100,100 Z`
  // Keeps a label inside the plot: centred in the middle, flush at the edges.
  const label = (value: number) => ({
    left: `${x(value)}%`,
    transform: `translateX(-${x(value)}%)`,
  })
  const summary = (value: number) =>
    `${formatNumber(value)} points: better than ${formatPercentile(shareBelow(others, value))} of ${comparedWith}`

  return (
    <figure className="score-curve">
      <div className="score-curve__own" aria-hidden="true">
        <span style={label(score)}>
          {name} <strong>{formatNumber(score, 2)}</strong>
        </span>
      </div>
      <div
        className="score-curve__plot"
        role="slider"
        tabIndex={0}
        aria-label={`Scores of ${comparedWith}`}
        aria-valuemin={Math.round(min)}
        aria-valuemax={Math.round(max)}
        aria-valuenow={Math.round(pointed ?? score)}
        aria-valuetext={summary(pointed ?? score)}
        onPointerMove={(event) => {
          const box = event.currentTarget.getBoundingClientRect()
          const share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width))
          setPointed(min + share * (max - min))
        }}
        onPointerLeave={() => setPointed(null)}
        onBlur={() => setPointed(null)}
        onKeyDown={(event) => {
          const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key]
          if (step !== undefined) {
            event.preventDefault()
            const next = (pointed ?? score) + (step * (max - min)) / 50
            setPointed(Math.min(max, Math.max(min, next)))
          } else if (event.key === 'Escape') {
            setPointed(null)
          }
        }}
      >
        {/* Stretched to the plot, so anything that mustn't be is outside of it. */}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <clipPath id={clipId}>
            <rect width={x(score)} height="100" />
          </clipPath>
          <path className="score-curve__area" d={area} />
          <path className="score-curve__beaten" d={area} clipPath={`url(#${clipId})`} />
          <path className="score-curve__line" d={`M${line}`} />
        </svg>
        {others.length <= MAX_MARKS &&
          others.map((other, index) => (
            <span
              key={index}
              className="score-curve__mark"
              style={{ left: `${x(other)}%` }}
            />
          ))}
        <span className="score-curve__stem" style={{ left: `${x(score)}%` }} />
        <span
          className="score-curve__dot"
          style={{ left: `${x(score)}%`, top: `${y(heightAt(score))}%` }}
        />
        {pointed !== null && (
          <>
            <span className="score-curve__crosshair" style={{ left: `${x(pointed)}%` }} />
            <span className="score-curve__tooltip" style={label(pointed)}>
              <strong>{formatNumber(pointed)} points</strong>
              <small>
                Better than {formatPercentile(shareBelow(others, pointed))}
              </small>
            </span>
          </>
        )}
      </div>
      <div className="score-curve__axis" aria-hidden="true">
        {axisTicks(min, max)
          // Centred on their place, which leaves no room for them at the very edges.
          .filter((tick) => x(tick) >= 5 && x(tick) <= 95)
          .map((tick) => (
            <span key={tick} style={{ left: `${x(tick)}%`, translate: '-50%' }}>
              {formatNumber(tick)}
            </span>
          ))}
      </div>
      <figcaption>
        Points of {comparedWith}. The higher the curve, the more drafts scored that much.
        {others.length <= MAX_MARKS && ' Each mark is one draft.'}
      </figcaption>
    </figure>
  )
}
