import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from '../api'
import { formatLocation, plural } from '../format'
import { errorMessage, useLoad } from '../hooks'
import type { ChunkingConfig, ChunkingStrategy, DocumentInfo } from '../types'
import { Location } from './TextPanel'
import { Loading, Notice, Pager } from './ui'

const LIMIT = 50

const STRATEGIES: Record<ChunkingStrategy, string> = {
  structure: 'By section',
  sentence: 'By sentence',
  semantic: 'By topic',
  recursive: 'Recursive',
  fixed: 'Fixed size',
}

const same = (a: ChunkingConfig, b: ChunkingConfig) =>
  a.strategy === b.strategy && a.chunk_size === b.chunk_size && a.chunk_overlap === b.chunk_overlap

/** Mirrors the limits of the API, so mistakes show before a request is made. */
export function checkChunking(config: ChunkingConfig, largest: number): string | null {
  if (!(config.chunk_size >= 50 && config.chunk_size <= largest))
    return `Maximum tokens must be between 50 and ${largest}.`
  if (!(config.chunk_overlap >= 0 && config.chunk_overlap <= Math.floor(config.chunk_size / 2)))
    return 'Overlap must be between 0 and half of the maximum.'
  return null
}

export function ChunksPanel({
  document,
  marked,
  onShowPage,
  onApply,
}: {
  document: DocumentInfo
  /** The index of a chunk to open and highlight, such as a search result. */
  marked: number | null
  onShowPage?: (page: number) => void
  onApply: (config: ChunkingConfig) => Promise<void>
}) {
  const saved = document.chunking
  const [draft, setDraft] = useState(saved)
  const [shown, setShown] = useState(saved)
  const [offset, setOffset] = useState(
    marked !== null && marked < document.chunk_count ? marked - (marked % LIMIT) : 0,
  )
  const [applying, setApplying] = useState(false)

  const estimated = document.token_counter?.startsWith('estimate') ?? true
  const isPreview = !same(shown, saved)
  const { data: config } = useLoad(api.config)
  const problem = checkChunking(draft, config?.max_chunk_tokens ?? 2000)
  const { data, error } = useLoad(
    useCallback(
      () =>
        isPreview
          ? api.previewChunks(document.id, shown, LIMIT, offset)
          : api.chunks(document.id, LIMIT, offset),
      [document.id, shown, isPreview, offset],
    ),
  )

  const markedItem = useRef<HTMLLIElement>(null)
  const loaded = data !== null
  useEffect(() => {
    if (loaded) markedItem.current?.scrollIntoView({ block: 'center' })
  }, [loaded])

  const show = (config: ChunkingConfig) => {
    setDraft(config)
    setShown(config)
    setOffset(0)
  }

  return (
    <>
      <form
        className="flex flex-wrap items-end gap-3 border-b border-line p-4 text-sm"
        onSubmit={(event) => {
          event.preventDefault()
          if (!problem) show(draft)
        }}
      >
        <label className="grid gap-1">
          <span className="text-muted">Method</span>
          <select
            className="field"
            value={draft.strategy}
            onChange={(event) =>
              setDraft({ ...draft, strategy: event.target.value as ChunkingStrategy })
            }
          >
            {Object.entries(STRATEGIES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1">
          <span className="text-muted">Maximum tokens</span>
          <input
            type="number"
            className="field w-28"
            value={Number.isNaN(draft.chunk_size) ? '' : draft.chunk_size}
            onChange={(event) => setDraft({ ...draft, chunk_size: event.target.valueAsNumber })}
          />
        </label>
        <label className="grid gap-1">
          <span className="text-muted">Overlap</span>
          <input
            type="number"
            className="field w-24"
            value={Number.isNaN(draft.chunk_overlap) ? '' : draft.chunk_overlap}
            onChange={(event) => setDraft({ ...draft, chunk_overlap: event.target.valueAsNumber })}
          />
        </label>
        <button className="btn" disabled={problem !== null || same(draft, shown)}>
          Preview
        </button>
        {problem && (
          <p className="w-full text-red-800" role="alert">
            {problem}
          </p>
        )}
      </form>

      {isPreview && (
        <div className="p-4 pb-0">
          <Notice
            kind="warning"
            action={
              <span className="flex shrink-0 gap-3 font-medium">
                <button className="underline" onClick={() => show(saved)}>
                  Discard
                </button>
                <button
                  className="underline"
                  disabled={applying}
                  onClick={async () => {
                    setApplying(true)
                    await onApply(shown)
                    setApplying(false)
                  }}
                >
                  Save
                </button>
              </span>
            }
          >
            This is a preview. The saved chunks have not changed.
          </Notice>
        </div>
      )}

      {error ? (
        <div className="p-4">
          <Notice kind="error">{errorMessage(error)}</Notice>
        </div>
      ) : !data ? (
        <Loading />
      ) : (
        <>
          <p className="px-4 pt-4 text-sm text-muted">
            {plural(data.stats.count, 'chunk')}. {estimated ? 'Tokens (estimated)' : 'Tokens'}: {data.stats.min_tokens}{' '}
            smallest, {data.stats.median_tokens} median, {data.stats.max_tokens} largest.
          </p>
          <ol className="space-y-3 p-4">
            {data.items.map((chunk) => {
              const place = formatLocation(chunk)
              const isMarked = !isPreview && chunk.index === marked
              return (
                <li
                  key={chunk.chunk_id}
                  ref={isMarked ? markedItem : undefined}
                  aria-current={isMarked || undefined}
                  className={`rounded-md border ${
                    isMarked ? 'border-accent ring-1 ring-accent' : 'border-line'
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-canvas px-3 py-2 text-xs text-muted">
                    <span className="font-semibold text-ink">#{chunk.index + 1}</span>
                    {place && <Location place={place} page={chunk.page_start} show={onShowPage} />}
                    <span>{plural(chunk.token_count, 'token')}</span>
                    {chunk.section_path.length > 0 && (
                      <span className="min-w-0 truncate">{chunk.section_path.join(' › ')}</span>
                    )}
                  </div>
                  <p className="px-3 py-2.5 text-sm leading-relaxed break-words whitespace-pre-wrap">
                    {chunk.text}
                  </p>
                </li>
              )
            })}
          </ol>
          <Pager offset={offset} limit={LIMIT} total={data.total} onChange={setOffset} />
        </>
      )}
    </>
  )
}
