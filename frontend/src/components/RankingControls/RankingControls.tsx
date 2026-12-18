/** The position chips and Copy / Download CSV buttons that Weekly Rankings and Streamers share.
 * They borrow Weekly Rankings' stylesheet rather than copying its rules, so a change to the chip or
 * button look reaches both pages. */

import { useState } from 'react'
import { copyText, downloadCsv } from '../../lib/csv'
import styles from '../../routes/WeeklyRankings.module.css'

export function PositionChips({
  chips,
  value,
  onChange,
}: {
  chips: readonly string[]
  value: string
  onChange: (chip: string) => void
}) {
  return (
    <div className={styles.chips} role="group" aria-label="Position">
      {chips.map((chip) => (
        <button
          key={chip}
          type="button"
          className={`mono ${styles.chip}`}
          aria-pressed={value === chip}
          onClick={() => onChange(chip)}
        >
          {chip}
        </button>
      ))}
    </div>
  )
}

export function CsvActions({
  csv,
  rowCount,
  fileName,
}: {
  csv: () => string
  rowCount: number
  fileName: string
}) {
  const [status, setStatus] = useState<string | null>(null)

  async function copy() {
    setStatus(await copyText(csv(), rowCount))
  }

  function download() {
    downloadCsv(csv(), fileName)
  }

  return (
    <div className={styles.actions}>
      <button type="button" className={styles.button} onClick={copy}>Copy</button>
      <button type="button" className={styles.button} onClick={download}>Download CSV</button>
      <span className={`mono ${styles.status}`} role="status">{status}</span>
    </div>
  )
}
