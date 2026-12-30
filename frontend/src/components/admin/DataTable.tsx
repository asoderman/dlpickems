import { Fragment, useState, type ReactNode } from 'react'
import type { AdminTableColumn } from './AdminTable'

export type DataTableColumn<T> = AdminTableColumn<T> & {
  /** What the column sorts by; without it the column can't be sorted. */
  value?: (row: T) => string | number | null
  /** Also match the search box against `value`. */
  searchable?: boolean
  numeric?: boolean
  /** Explains the column, in a tooltip beside its header. */
  hint?: string
}

type DataTableProps<T> = {
  columns: DataTableColumn<T>[]
  /** null while loading. Already narrowed by any `filters`. */
  rows: T[] | null
  error: string | null
  /** How many rows there are before `filters`. */
  total: number
  rowKey: (row: T) => number
  /** Plural name of the rows, e.g. "players". */
  noun: string
  search: string
  onSearch: (search: string) => void
  /** Extra controls beside the search box. */
  filters?: ReactNode
  /** Content of the panel that opens under a row. */
  renderDetail?: (row: T) => ReactNode
  /** Key of the row whose panel is open. */
  openKey?: number | null
  onOpen?: (key: number | null) => void
}

type Sort = { header: string; descending: boolean }

function compare(a: string | number, b: string | number): number {
  return typeof a === 'number' && typeof b === 'number'
    ? a - b
    : String(a).localeCompare(String(b), undefined, {
        numeric: true,
        sensitivity: 'base',
      })
}

/** An admin list with search, filters, sortable columns and a panel per row. */
export function DataTable<T>({
  columns,
  rows,
  error,
  total,
  rowKey,
  noun,
  search,
  onSearch,
  filters,
  renderDetail,
  openKey = null,
  onOpen,
}: DataTableProps<T>) {
  const [sort, setSort] = useState<Sort | null>(null)

  const needle = search.trim().toLowerCase()
  const searched = columns.filter((column) => column.searchable)
  let shown = (rows ?? []).filter(
    (row) =>
      needle === '' ||
      searched.some((column) =>
        String(column.value?.(row) ?? '')
          .toLowerCase()
          .includes(needle),
      ),
  )
  const sortValue = columns.find((column) => column.header === sort?.header)?.value
  if (sort !== null && sortValue !== undefined) {
    shown = shown.toSorted((a, b) => {
      const left = sortValue(a)
      const right = sortValue(b)
      // Rows without a value stay at the end either way.
      if (left === null || right === null) {
        return Number(left === null) - Number(right === null)
      }
      return compare(left, right) * (sort.descending ? -1 : 1)
    })
  }

  // Ascending, descending, then back to the original order.
  function toggleSort(header: string) {
    if (sort?.header !== header) {
      setSort({ header, descending: false })
    } else {
      setSort(sort.descending ? null : { header, descending: true })
    }
  }

  const width = columns.length + (renderDetail === undefined ? 0 : 1)

  return (
    <div className="admin-card admin-data">
      <div className="admin-toolbar">
        <input
          type="search"
          aria-label={`Search ${noun}`}
          placeholder={`Search ${noun}…`}
          value={search}
          onChange={(event) => onSearch(event.target.value)}
        />
        {filters}
        {rows !== null && (
          <span className="admin-toolbar__count">
            {shown.length === total ? `${total} total` : `${shown.length} of ${total}`}
          </span>
        )}
      </div>
      {error !== null && <p className="error">{error}</p>}
      <div className="admin-data__scroll">
        <table className="admin-table">
          <thead>
            <tr>
              {renderDetail !== undefined && (
                <th className="admin-table__toggle">
                  <span className="visually-hidden">Details</span>
                </th>
              )}
              {columns.map((column) => {
                const direction =
                  sort?.header !== column.header
                    ? undefined
                    : sort.descending
                      ? 'descending'
                      : 'ascending'
                return (
                  <th
                    key={column.header}
                    className={column.numeric ? 'admin-table__number' : undefined}
                    aria-sort={direction}
                  >
                    {column.value === undefined ? (
                      column.header
                    ) : (
                      <button
                        type="button"
                        className="admin-sort"
                        onClick={() => toggleSort(column.header)}
                      >
                        {column.header}
                        <span aria-hidden="true">
                          {direction === undefined
                            ? '↕'
                            : direction === 'ascending'
                              ? '↑'
                              : '↓'}
                        </span>
                      </button>
                    )}
                    {column.hint !== undefined && (
                      <span className="admin-info" tabIndex={0}>
                        <span aria-hidden="true">i</span>
                        <span className="admin-info__tooltip" role="tooltip">
                          {column.hint}
                        </span>
                      </span>
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => {
              const key = rowKey(row)
              const open = renderDetail !== undefined && key === openKey
              return (
                <Fragment key={key}>
                  <tr className={open ? 'admin-table__open' : undefined}>
                    {renderDetail !== undefined && (
                      <td className="admin-table__toggle">
                        <button
                          type="button"
                          className="admin-toggle"
                          aria-label="Details"
                          aria-expanded={open}
                          onClick={() => onOpen?.(open ? null : key)}
                        >
                          ›
                        </button>
                      </td>
                    )}
                    {columns.map((column) => (
                      <td
                        key={column.header}
                        className={column.numeric ? 'admin-table__number' : undefined}
                      >
                        {column.render(row)}
                      </td>
                    ))}
                  </tr>
                  {open && (
                    <tr className="admin-table__detail">
                      <td colSpan={width}>{renderDetail(row)}</td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
            {shown.length === 0 && error === null && (
              <tr>
                <td colSpan={width} className="admin-table__empty">
                  {rows === null
                    ? 'Loading…'
                    : total === 0
                      ? `No ${noun} yet.`
                      : `No ${noun} match.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
