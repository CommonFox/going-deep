import { useMemo, useState, type CSSProperties, type ReactNode } from 'react'
import styles from './DataTable.module.css'

export interface Column<T> {
  key: string
  header: string
  sortable?: boolean
  /** Backs both default rendering and sort comparisons. */
  accessor?: (row: T) => string | number | null
  /** Overrides the default `String(accessor(row))` rendering — e.g. to apply an `unknown` tone. */
  render?: (row: T) => ReactNode
  /** Inline style for this column's cell in `row` — the Stats heat-map tint. Applied to the <td>
   * itself so the tint fills the cell rather than leaving a gap around a styled child. */
  cellStyle?: (row: T) => CSSProperties | undefined
}

/** The sortable, narrow-readable data table every real page (#128, #129) renders through, rather
 * than each page building its own. Renders a real <table> above 480px and switches to a stacked
 * label:value card per row below it via CSS — no JS breakpoint logic, no horizontal scroll at
 * 320px (see DataTable.module.css).
 *
 * #186: `onRowSelect` is optional — a table with no caller-provided handler renders exactly as
 * before, no click affordance at all. `selectedRowKey` is compared against `rowKey`'s own return
 * value rather than object identity, since sorting produces new row objects each render for the
 * same underlying player. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  defaultSortKey,
  defaultSortDir = 'asc',
  selectedRowKey,
  onRowSelect,
}: {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T, index: number) => string
  /** Sorts on mount without waiting for a header click, and shows that column's ▲/▼ from the
   * start — for a page like /waiver whose Streamlit original always showed an active sort choice,
   * rather than an unsorted table until the first click. */
  defaultSortKey?: string
  defaultSortDir?: 'asc' | 'desc'
  selectedRowKey?: string | null
  onRowSelect?: (row: T, index: number) => void
}) {
  const [sortKey, setSortKey] = useState<string | null>(defaultSortKey ?? null)
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>(defaultSortDir)

  const sortedRows = useMemo(() => {
    const column = columns.find((c) => c.key === sortKey)
    if (!column?.accessor) return rows

    // Direction flips the sign of a real comparison, never the null placement — reversing the
    // whole sorted array after the fact (the previous approach) moved nulls from the end to the
    // start on 'desc', which is exactly the placement this rule forbids.
    return [...rows].sort((a, b) => {
      const av = column.accessor!(a)
      const bv = column.accessor!(b)
      if (av == null && bv == null) return 0
      if (av == null) return 1 // nulls sort last regardless of direction
      if (bv == null) return -1
      const comparison = av < bv ? -1 : av > bv ? 1 : 0
      return sortDir === 'asc' ? comparison : -comparison
    })
  }, [rows, sortKey, sortDir, columns])

  function handleSort(column: Column<T>) {
    if (!column.sortable) return
    if (sortKey === column.key) {
      setSortDir((direction) => (direction === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(column.key)
      setSortDir('asc')
    }
  }

  return (
    <div className={styles.wrapper}>
      <table className={styles.table}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                className="label"
                data-sortable={column.sortable}
                onClick={() => handleSort(column)}
              >
                {column.header}
                {sortKey === column.key ? (sortDir === 'asc' ? ' ▲' : ' ▼') : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sortedRows.map((row, index) => {
            const key = rowKey(row, index)
            const selected = onRowSelect != null && key === selectedRowKey
            return (
              <tr
                key={key}
                className={onRowSelect ? `${styles.row} ${styles.selectable}` : styles.row}
                data-selected={selected}
                aria-selected={onRowSelect ? selected : undefined}
                tabIndex={onRowSelect ? 0 : undefined}
                onClick={onRowSelect ? () => onRowSelect(row, index) : undefined}
                onKeyDown={
                  onRowSelect
                    ? (event) => {
                        if (event.key !== 'Enter' && event.key !== ' ') return
                        event.preventDefault()
                        onRowSelect(row, index)
                      }
                    : undefined
                }
              >
                {columns.map((column) => (
                  <td
                    key={column.key}
                    className={`mono ${styles.cell}`}
                    data-label={column.header}
                    style={column.cellStyle?.(row)}
                  >
                    {column.render ? column.render(row) : String(column.accessor?.(row) ?? '')}
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
