import { NO_REGION, REGION_OPTIONS } from './regions'

/** Region dropdown for a table toolbar; pair it with `matchesRegion`. */
export function RegionFilter({
  value,
  onChange,
}: {
  value: string
  onChange: (value: string) => void
}) {
  return (
    <select
      aria-label="Filter by region"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">All regions</option>
      {REGION_OPTIONS.map((region) => (
        <option key={region.value} value={region.value}>
          {region.label}
        </option>
      ))}
      <option value={NO_REGION}>Not set</option>
    </select>
  )
}
