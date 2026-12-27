import { useCallback, useState } from 'react'

import { api } from '../api'
import { formatLocation } from '../format'
import { errorMessage, useLoad } from '../hooks'
import type { Block } from '../types'
import { MarkdownTable } from './MarkdownTable'
import { Loading, Notice, Pager } from './ui'

const LIMIT = 100

export function TextPanel({
  id,
  onShowPage,
}: {
  id: string
  onShowPage?: (page: number) => void
}) {
  const [offset, setOffset] = useState(0)
  const { data, error } = useLoad(useCallback(() => api.blocks(id, LIMIT, offset), [id, offset]))

  if (error)
    return (
      <div className="p-4">
        <Notice kind="error">{errorMessage(error)}</Notice>
      </div>
    )
  if (!data) return <Loading />
  return (
    <>
      <div className="px-4 py-2">
        {data.items.map((block, position) => {
          const place = blockLocation(block)
          const previous = data.items[position - 1]
          const showPlace = place && (!previous || blockLocation(previous) !== place)
          return (
            <div key={block.index} className="grid grid-cols-[5.5rem_1fr] gap-3 py-1.5">
              <div className="pt-0.5 text-xs text-muted">
                {showPlace && <Location place={place} page={block.page_number} show={onShowPage} />}
              </div>
              <BlockText block={block} />
            </div>
          )
        })}
      </div>
      <Pager offset={offset} limit={LIMIT} total={data.total} onChange={setOffset} />
    </>
  )
}

const blockLocation = (block: Block) =>
  formatLocation({
    page_start: block.page_number,
    page_end: block.page_number,
    line_start: block.line_start,
    line_end: block.line_end,
  })

export function Location({
  place,
  page,
  show,
}: {
  place: string
  page: number | null
  show?: (page: number) => void
}) {
  if (page === null || !show) return <span>{place}</span>
  return (
    <button
      className="text-accent underline-offset-2 hover:underline"
      onClick={() => show(page)}
      title="Show this page in the original"
    >
      {place}
    </button>
  )
}

function BlockText({ block }: { block: Block }) {
  if (block.type === 'heading')
    return (
      <p className={`font-semibold ${(block.level ?? 1) <= 2 ? 'text-base' : 'text-sm'}`}>
        {block.text}
      </p>
    )
  if (block.type === 'table') return <MarkdownTable text={block.text} />
  if (block.type === 'code')
    return (
      <pre className="overflow-x-auto rounded bg-canvas p-3 font-mono text-xs">{block.text}</pre>
    )
  return <p className="text-sm leading-relaxed break-words whitespace-pre-wrap">{block.text}</p>
}
