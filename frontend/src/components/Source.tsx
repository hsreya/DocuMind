import { Link } from 'react-router'

import { formatLocation } from '../format'
import type { Passage, SearchHit } from '../types'

/** Opens the exact chunk in its document, and the page beside it. */
export function sourceLink(documentId: string, chunk: number | null, page: number | null): string {
  const target = new URLSearchParams()
  if (page !== null) target.set('page', String(page))
  if (chunk !== null) target.set('chunk', String(chunk))
  return `/documents/${documentId}?${target}`
}

export function Source({
  source,
  chunk,
}: {
  source: SearchHit | Passage
  /** The index of the chunk to open. */
  chunk: number
}) {
  const place = formatLocation(source)
  return (
    <p className="text-sm text-muted">
      <Link
        to={sourceLink(source.document_id, chunk, source.page_start)}
        className="font-medium break-words text-accent hover:underline"
      >
        {source.document_name}
        {place && `, ${place.toLowerCase()}`}
      </Link>
      {source.section_path.length > 0 && ` · ${source.section_path.join(' › ')}`}
    </p>
  )
}
