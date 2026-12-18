/** The position chips and Copy / Download CSV buttons that Weekly Rankings and Streamers share.
 * They borrow Weekly Rankings' stylesheet rather than copying its rules, so a change to the chip or
 * button look reaches both pages. */

import { useState } from 'react'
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
    try {
      await navigator.clipboard.writeText(csv())
      setStatus(`Copied ${rowCount} rows`)
    } catch {
      setStatus('Copy failed — use Download CSV')
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([csv()], { type: 'text/csv' }))
    const link = document.createElement('a')
    link.href = url
    link.download = fileName
    link.click()
    // Revoking right after click() cancels the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className={styles.actions}>
      <button type="button" className={styles.button} onClick={copy}>Copy</button>
      <button type="button" className={styles.button} onClick={download}>Download CSV</button>
      <span className={`mono ${styles.status}`} role="status">{status}</span>
    </div>
  )
}
