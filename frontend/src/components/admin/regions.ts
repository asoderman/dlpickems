import type { Region } from '../../types'

export const REGION_OPTIONS: { value: Region; label: Region }[] = [
  { value: 'NA', label: 'NA' },
  { value: 'EU', label: 'EU' },
  { value: 'APAC', label: 'APAC' },
]

/** Filter value for rows without a region; `''` means every row. */
export const NO_REGION = 'none'

export function matchesRegion(region: Region | null, filter: string): boolean {
  return filter === '' || (region ?? NO_REGION) === filter
}
