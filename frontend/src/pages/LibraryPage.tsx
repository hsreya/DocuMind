import { FileText, Search, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api'
import { DeleteDocument } from '../components/DeleteDocument'
import { isWorking, Loading, Notice, Pager, StatusBadge } from '../components/ui'
import { UploadPanel } from '../components/UploadPanel'
import { formatBytes, formatDate, plural } from '../format'
import { errorMessage, useLoad, usePolling } from '../hooks'
import type { DocumentInfo } from '../types'

const LIMIT = 50

export function LibraryPage() {
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [collection, setCollection] = useState('')
  const [offset, setOffset] = useState(0)
  const [deleting, setDeleting] = useState<DocumentInfo | null>(null)

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim())
      setOffset(0)
    }, 250)
    return () => clearTimeout(timer)
  }, [search])

  const config = useLoad(api.config)
  const collections = useLoad(api.collections)
  const documents = useLoad(
    useCallback(
      () => api.documents({ q: query, status, collection, limit: LIMIT, offset }),
      [query, status, collection, offset],
    ),
  )
  const items = documents.data?.items ?? []
  usePolling(documents.reload, items.some(isWorking))

  const error = documents.error ?? config.error
  const filtered = query !== '' || status !== '' || collection !== ''

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold tracking-tight">Document library</h1>

      {error && (
        <Notice
          kind="error"
          action={
            <button
              className="font-medium underline"
              onClick={() => {
                void config.reload()
                void documents.reload()
              }}
            >
              Try again
            </button>
          }
        >
          {errorMessage(error)}
        </Notice>
      )}

      {config.data && <UploadPanel config={config.data} onUploaded={documents.reload} />}

      {documents.data && (documents.data.total > 0 || filtered) && (
        <section className="panel overflow-hidden" aria-label="Documents">
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <label className="relative min-w-52 flex-1">
              <Search className="absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
              <input
                type="search"
                className="field w-full pl-8"
                placeholder="Search by name or title"
                aria-label="Search by name or title"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            {collections.data && collections.data.length > 0 && (
              <select
                className="field max-w-56"
                aria-label="Collection"
                value={collection}
                onChange={(event) => {
                  setCollection(event.target.value)
                  setOffset(0)
                }}
              >
                <option value="">All collections</option>
                {collections.data.map(({ id, name }) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            )}
            <select
              className="field"
              aria-label="Status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value)
                setOffset(0)
              }}
            >
              <option value="">All statuses</option>
              <option value="ready">Ready</option>
              <option value="processing">Processing</option>
              <option value="queued">Queued</option>
              <option value="failed">Failed</option>
            </select>
          </div>

          {items.length === 0 ? (
            <p className="p-6 text-sm text-muted">No document matches these filters.</p>
          ) : (
            <ul className="divide-y divide-line">
              {items.map((document) => (
                <Row key={document.id} document={document} onDelete={() => setDeleting(document)} />
              ))}
            </ul>
          )}
          <Pager offset={offset} limit={LIMIT} total={documents.data.total} onChange={setOffset} />
        </section>
      )}

      {documents.data?.total === 0 && !filtered && (
        <p className="text-sm text-muted">
          Your library is empty. Add a document to see its text, pages and chunks.
        </p>
      )}
      {!documents.data && !documents.error && <Loading />}

      {deleting && (
        <DeleteDocument
          document={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            setDeleting(null)
            void documents.reload()
          }}
        />
      )}
    </div>
  )
}

function Row({ document, onDelete }: { document: DocumentInfo; onDelete: () => void }) {
  const facts = [
    document.file_type.toUpperCase(),
    formatBytes(document.size_bytes),
    document.page_count !== null && plural(document.page_count, 'page'),
    document.status === 'ready' && plural(document.chunk_count, 'chunk'),
    formatDate(document.created_at),
  ].filter(Boolean)
  return (
    <li className="flex items-center gap-3 px-4 py-3 hover:bg-canvas">
      <FileText className="size-5 shrink-0 text-muted" aria-hidden />
      <div className="min-w-0 flex-1">
        <Link
          to={`/documents/${document.id}`}
          className="block truncate font-medium hover:text-accent hover:underline"
        >
          {document.filename}
        </Link>
        <p className="mt-0.5 text-sm text-muted">{facts.join(' · ')}</p>
        {document.error_message && (
          <p className="mt-0.5 text-sm text-red-800">{document.error_message}</p>
        )}
        {document.index_error && (
          <p className="mt-0.5 text-sm text-amber-800">{document.index_error}</p>
        )}
        {document.warnings.length > 0 && (
          <p className="mt-0.5 text-sm text-amber-800">
            {plural(document.warnings.length, 'warning')}
          </p>
        )}
      </div>
      <StatusBadge document={document} />
      <button
        className="rounded p-2 text-muted hover:bg-red-50 hover:text-red-800"
        aria-label={`Delete ${document.filename}`}
        onClick={onDelete}
      >
        <Trash2 className="size-4" aria-hidden />
      </button>
    </li>
  )
}
