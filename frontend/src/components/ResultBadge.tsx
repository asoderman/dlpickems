/** Whether a match was won; a dash when the result is unknown. */
export function ResultBadge({ won }: { won: boolean | null }) {
  if (won === null) {
    return <span aria-label="Unknown result">–</span>
  }
  return (
    <span className="result-badge" data-won={won}>
      {won ? 'Win' : 'Loss'}
    </span>
  )
}
