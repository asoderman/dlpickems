import type { ReactNode } from 'react'

export type AdminTableColumn<T> = {
  header: string
  render: (row: T) => ReactNode
}

type AdminTableProps<T> = {
  columns: AdminTableColumn<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
}

/** A generic structural table used to display admin data (e.g. rosters, stats). */
export function AdminTable<T>({ columns, rows, rowKey }: AdminTableProps<T>) {
  return (
    <div className="admin-scroll">
      <table className="admin-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.header}>{column.header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((column) => (
                <td key={column.header}>{column.render(row)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
