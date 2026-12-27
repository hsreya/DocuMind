import { formatBytes, formatDate, formatMs, plural } from '../format'
import type { DocumentInfo } from '../types'

const LABELS: Record<string, string> = {
  scanned_pages: 'Scanned pages',
  ocr_applied: 'OCR used',
  removed_headers_footers: 'Headers and footers removed',
  hidden_characters_removed: 'Invisible characters removed',
  garbled_ratio: 'Unreadable characters',
  encoding: 'Encoding',
  line_count: 'Lines',
}

function show(key: string, value: unknown): string {
  if (key === 'garbled_ratio') return `${(Number(value) * 100).toFixed(1)}%`
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'None'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  return String(value)
}

export function DetailsPanel({ document }: { document: DocumentInfo }) {
  const ready = document.status === 'ready'
  const rows: [string, string | null][] = [
    ['Title', document.title],
    ['Author', document.author],
    ['Size', formatBytes(document.size_bytes)],
    ['Added', formatDate(document.created_at)],
    ['Pages', document.page_count?.toLocaleString() ?? null],
    ['Characters', ready ? document.char_count.toLocaleString() : null],
    ['Extraction time', ready ? formatMs(document.timings_ms.extraction ?? 0) : null],
    ['Chunking time', ready ? formatMs(document.timings_ms.chunking ?? 0) : null],
    [
      'Embedding time',
      ready && document.timings_ms.embedding !== undefined
        ? `${formatMs(document.timings_ms.embedding)} for ${plural(document.embedded_count, 'new vector')}`
        : null,
    ],
    ['Embedding model', document.embedding_model],
    ...Object.entries(ready ? document.extraction : {}).map(
      ([key, value]): [string, string] => [LABELS[key] ?? key, show(key, value)],
    ),
    ['SHA-256', document.sha256],
  ]
  return (
    <dl className="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-6 gap-y-2.5 p-4 text-sm">
      {rows
        .filter(([, value]) => value)
        .map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd className="min-w-0 break-words">{value}</dd>
          </div>
        ))}
    </dl>
  )
}
