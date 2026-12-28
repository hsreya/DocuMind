import { useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api'
import { Loading, Notice } from '../components/ui'
import { plural } from '../format'
import { errorMessage, useLoad, usePolling } from '../hooks'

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
        ['Reranking model', index.reranker_model],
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
          have vectors that are close to each other. The{' '}
          <Link to="/search" className="text-accent underline">
            search page
          </Link>{' '}
          uses them.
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
        </>
      )}
    </div>
  )
}
