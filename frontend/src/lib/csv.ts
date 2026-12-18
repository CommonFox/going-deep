/** CSV and clipboard/download helpers shared by every page that offers Copy and CSV. */

export function csvCell(value: string | number | null | undefined): string {
  if (value == null) return ''
  const text = String(value)
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/** Resolves to a status line for the page to show. */
export async function copyText(text: string, rowCount: number): Promise<string> {
  try {
    await navigator.clipboard.writeText(text)
    return `Copied ${rowCount} rows`
  } catch {
    return 'Copy failed — use Download CSV'
  }
}

export function downloadCsv(text: string, fileName: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  // Revoking right after click() cancels the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
