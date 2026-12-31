import type { ReactNode } from 'react'

export type StatsColumn<T> = {
  header: string
  render: (row: T) => ReactNode
  /** Numbers line up on the right. */
  numeric?: boolean
}

type StatsTableProps<T> = {
  /** Read by screen readers; the visible heading is up to the page. */
  caption: string
  columns: StatsColumn<T>[]
  rows: T[]
  rowKey: (row: T) => number
  /** Keep the first two columns, an icon and a name, in view while scrolling. */
  fixed?: boolean
}

/**
 * A read-only table that scrolls sideways when it doesn't fit. A link with the
 * class `stats-table__row-link` makes its whole row clickable.
 */
export function StatsTable<T>({
  caption,
  columns,
  rows,
  rowKey,
  fixed = false,
}: StatsTableProps<T>) {
  return (
    <div
      className={fixed ? 'stats-table stats-table--fixed' : 'stats-table'}
      // So that the arrow keys can scroll it.
      {...(fixed && { tabIndex: 0, role: 'region', 'aria-label': caption })}
    >
      <div className="stats-table__rows">
        <table>
          <caption className="visually-hidden">{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.header} scope="col" data-numeric={column.numeric}>
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={rowKey(row)}>
                {columns.map((column) => (
                  <td key={column.header} data-numeric={column.numeric}>
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
