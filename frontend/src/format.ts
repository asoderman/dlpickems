/** Dates are shown in the visitor's own time zone and language. */
export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })
}

/** When someone was on a team. Either end can be unknown or open. */
export function formatPeriod(since: string | null, until: string | null): string {
  if (since === null) {
    return until === null ? '' : `Until ${formatDate(until)}`
  }
  if (until === null) {
    const word = Date.parse(since) > Date.now() ? 'From' : 'Since'
    return `${word} ${formatDate(since)}`
  }
  const [from, to] = [formatDate(since), formatDate(until)]
  return from === to ? from : `${from} – ${to}`
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

/** The same time on the US east coast, naming the zone: EST, or EDT in summer. */
export function formatEasternTime(iso: string): string {
  return new Date(iso).toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'America/New_York',
    timeZoneName: 'short',
  })
}

/** Minutes and seconds, as in the game: "34:10". */
export function formatDuration(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

/** "1st", "2nd", "11th". */
export function formatRank(rank: number): string {
  const suffix = { one: 'st', two: 'nd', few: 'rd', other: 'th' } as Record<string, string>
  const rule = new Intl.PluralRules('en', { type: 'ordinal' }).select(rank)
  return `${rank}${suffix[rule]}`
}

/** Rounded down, so that only beating everyone is 100%. */
export function formatPercentile(percentile: number): string {
  return `${Math.floor(percentile)}%`
}

/** "+12.40" or "−3.00". */
export function formatChange(value: number, decimals = 0): string {
  // Rounded first: next to nothing below zero is no loss.
  const rounded = Number(value.toFixed(decimals))
  return `${rounded < 0 ? '−' : '+'}${formatNumber(Math.abs(rounded), decimals)}`
}

export function formatNumber(value: number, decimals = 0): string {
  return value.toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
}
