export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatMs(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
}

function range(label: string, start: number, end: number | null): string {
  return end === null || end === start ? `${label} ${start}` : `${label}s ${start}–${end}`
}

/** Where a passage came from. Word files have neither pages nor lines, so this can be null. */
export function formatLocation(source: {
  page_start: number | null
  page_end: number | null
  line_start: number | null
  line_end: number | null
}): string | null {
  if (source.page_start !== null) return range('Page', source.page_start, source.page_end)
  if (source.line_start !== null) return range('Line', source.line_start, source.line_end)
  return null
}

export const plural = (count: number, noun: string) =>
  `${count.toLocaleString()} ${noun}${count === 1 ? '' : 's'}`
