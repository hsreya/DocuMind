import { useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api'
import { Loading, Notice } from '../components/ui'
import { formatLocation, plural } from '../format'
import { errorMessage, useLoad, usePolling } from '../hooks'
import type { NearestChunk } from '../types'

export function IndexPage() {
  const { data: index, error, reload } = useLoad(api.index)
  const [retryError, setRetryError] = useState<string | null>(null)
  const waiting = index ? index.documents.pending + index.documents.indexing : 0
  usePolling(reload, waiting > 0)

  async function retry() {
    setRetryError(null)
    try {
      await api.retryIndex()
    } catch (reason) {
      setRetryError(errorMessage(reason))
    }
    await reload()
  }

  const facts: [string, string][] = index
    ? [
        ['Embedding model', index.embedding_model],
        ['Vector size', `${index.dimensions} numbers`],
        ['Longest chunk', plural(index.max_chunk_tokens, 'token')],
        ['Vectors', index.vectors.toLocaleString()],
        ['Documents indexed', index.documents.indexed.toLocaleString()],
        ['Documents waiting', waiting.toLocaleString()],
      ]
    : []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Vector index</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Each chunk is stored as a vector that represents its meaning. Texts with a similar meaning
          have vectors that are close to each other.
        </p>
      </div>

      {(error || retryError) && (
        <Notice kind="error">{retryError ?? errorMessage(error)}</Notice>
      )}
      {!index && !error && <Loading />}

      {index && (
        <>
          {index.documents.failed > 0 && (
            <Notice
              kind="warning"
              action={
                <button className="font-medium underline" onClick={retry}>
                  Try again
                </button>
              }
            >
              {plural(index.documents.failed, 'document')} could not be indexed. The library shows
              the reason.
            </Notice>
          )}
          <dl className="panel grid gap-x-6 gap-y-4 p-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt className="text-muted">{label}</dt>
                <dd className="mt-0.5 font-medium break-words tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <TestBox empty={index.vectors === 0} />
        </>
      )}
    </div>
  )
}

function TestBox({ empty }: { empty: boolean }) {
  const [text, setText] = useState('')
  const [result, setResult] = useState<{ items: NearestChunk[]; took_ms: number } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function find() {
    setBusy(true)
    setError(null)
    try {
      setResult(await api.nearest(text))
    } catch (reason) {
      setResult(null)
      setError(errorMessage(reason))
    }
    setBusy(false)
  }

  return (
    <section className="panel" aria-labelledby="test-title">
      <div className="border-b border-line p-4">
        <h2 id="test-title" className="font-semibold">
          Test the index
        </h2>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Type a sentence or question to see the five closest chunks. This always returns the
          closest ones, even when none is relevant.
        </p>
        <form
          className="mt-3 flex flex-wrap gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void find()
          }}
        >
          <input
            className="field min-w-60 flex-1"
            aria-label="Text to compare"
            maxLength={1000}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <button className="btn btn-primary" disabled={busy || empty || !text.trim()}>
            Find closest chunks
          </button>
        </form>
        {empty && <p className="mt-2 text-sm text-muted">Add a document to the library first.</p>}
      </div>

      {error && (
        <div className="p-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {busy && !result && <Loading label="Comparing" />}
      {result && (
        <>
          <ol className="divide-y divide-line" aria-label="Closest chunks">
            {result.items.map((hit) => (
              <li key={hit.chunk_id} className="grid grid-cols-[4rem_1fr] gap-3 p-4 text-sm">
                <span className="font-semibold tabular-nums" title="Similarity, 1 is identical">
                  {hit.similarity.toFixed(3)}
                </span>
                <div className="min-w-0">
                  <p className="text-muted">
                    <Link
                      to={`/documents/${hit.document_id}`}
                      className="font-medium text-accent hover:underline"
                    >
                      {hit.document_name}
                    </Link>
                    {[formatLocation(hit), hit.section_path.join(' › ')]
                      .filter(Boolean)
                      .map((part) => ` · ${part}`)}
                  </p>
                  <p className="mt-1 line-clamp-4 leading-relaxed break-words whitespace-pre-wrap">
                    {hit.text}
                  </p>
                </div>
              </li>
            ))}
          </ol>
          <p className="border-t border-line px-4 py-2 text-xs text-muted">
            Took {result.took_ms} ms
          </p>
        </>
      )}
    </section>
  )
}
