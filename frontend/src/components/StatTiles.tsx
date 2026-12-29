type StatTilesProps = { stats: { label: string; value: string }[] }

/** A row of headline numbers. */
export function StatTiles({ stats }: StatTilesProps) {
  return (
    <dl className="stat-tiles">
      {stats.map(({ label, value }) => (
        <div key={label} className="stat-tiles__tile">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
