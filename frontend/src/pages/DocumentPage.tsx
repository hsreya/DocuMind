import { ArrowLeft, Download, RefreshCw, Trash2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { api, ApiError } from '../api'
import { ChunksPanel } from '../components/ChunksPanel'
import { DeleteDocument } from '../components/DeleteDocument'
import { DetailsPanel } from '../components/DetailsPanel'
import { TextPanel } from '../components/TextPanel'
import { isWorking, Loading, Notice, StatusBadge } from '../components/ui'
import { errorMessage, useLoad, usePolling } from '../hooks'
import type { ChunkingConfig } from '../types'

const TABS = ['Text', 'Chunks', 'Details'] as const
type Tab = (typeof TABS)[number]

export function DocumentPage() {
  const { id = '' } = useParams()
  const [params] = useSearchParams()
  const number = (name: string) => {
    const value = params.get(name)
    return value !== null && /^\d{1,9}$/.test(value) ? Number(value) : null
  }
  // A key per link, so no state from the previous document or passage survives.
  return (
    <DocumentView
      key={`${id}?${params}`}
      id={id}
      firstPage={number('page') || 1}
      markedChunk={number('chunk')}
    />
  )
}

function DocumentView({
  id,
  firstPage,
  markedChunk,
}: {
  id: string
  firstPage: number
  markedChunk: number | null
}) {
  const navigate = useNavigate()
  const { data: document, error, reload } = useLoad(useCallback(() => api.document(id), [id]))
  const [tab, setTab] = useState<Tab>(markedChunk === null ? 'Text' : 'Chunks')
  const [page, setPage] = useState(firstPage)
  const [deleting, setDeleting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const reading = document?.status === 'queued' || document?.status === 'processing'
  const working = document !== null && isWorking(document)
  usePolling(reload, working)

  async function reprocess(chunking?: ChunkingConfig) {
    setActionError(null)
    try {
      await api.reprocess(id, chunking)
    } catch (reason) {
      setActionError(errorMessage(reason))
    }
    await reload()
  }

  const back = (
    <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden />
      Library
    </Link>
  )

  if (!document) {
    if (!error) return <Loading />
    const missing = error instanceof ApiError && error.code === 'document_not_found'
    return (
      <div className="space-y-4">
        {back}
        <Notice kind="error">
          {missing ? 'This document does not exist or was deleted.' : errorMessage(error)}
        </Notice>
      </div>
    )
  }

  const isPdf = document.file_type === 'pdf'
  const showPage = isPdf ? setPage : undefined

  return (
    <div className="space-y-4">
      {back}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight break-words">{document.filename}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted">
            <StatusBadge document={document} />
            {document.title && document.title !== document.filename && (
              <span>{document.title}</span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <a className="btn" href={api.fileUrl(id)} download={document.filename}>
            <Download className="size-4" aria-hidden />
            Download
          </a>
          <button className="btn" disabled={working} onClick={() => reprocess()}>
            <RefreshCw className="size-4" aria-hidden />
            Reprocess
          </button>
          <button className="btn text-red-800" onClick={() => setDeleting(true)}>
            <Trash2 className="size-4" aria-hidden />
            Delete
          </button>
        </div>
      </div>

      {(actionError || error) && (
        <Notice kind="error">{actionError ?? errorMessage(error)}</Notice>
      )}
      {document.error_message && <Notice kind="error">{document.error_message}</Notice>}
      {document.index_error && (
        <Notice
          kind="warning"
          action={
            <Link to="/index" className="shrink-0 font-medium underline">
              Open the index page
            </Link>
          }
        >
          You can read this document, but it is not in the index. {document.index_error}
        </Notice>
      )}
      {document.warnings.map((warning) => (
        <Notice key={warning.code} kind="warning">
          {warning.message}
          {warning.pages.length > 0 && ` Pages: ${warning.pages.join(', ')}.`}
        </Notice>
      ))}

      <div className={isPdf ? 'grid gap-4 lg:grid-cols-2' : ''}>
        {isPdf && (
          // Browsers only read "#page=" when the frame loads, hence the key.
          <iframe
            key={page}
            title={`${document.filename}, page ${page}`}
            src={`${api.fileUrl(id)}#page=${page}`}
            className="panel h-[70vh] w-full lg:sticky lg:top-4 lg:h-[calc(100vh-2rem)]"
          />
        )}

        <section className="panel min-w-0 self-start overflow-hidden">
          <div role="tablist" className="flex gap-1 border-b border-line px-2">
            {TABS.map((name) => (
              <button
                key={name}
                role="tab"
                aria-selected={tab === name}
                onClick={() => setTab(name)}
                className={`-mb-px border-b-2 px-3 py-2.5 text-sm font-medium ${
                  tab === name
                    ? 'border-accent text-accent'
                    : 'border-transparent text-muted hover:text-ink'
                }`}
              >
                {name}
              </button>
            ))}
          </div>
          <div role="tabpanel" aria-label={tab}>
            {tab === 'Details' ? (
              <DetailsPanel document={document} />
            ) : document.status !== 'ready' ? (
              reading ? (
                <Loading label="Reading the document" />
              ) : (
                <p className="p-6 text-sm text-muted">There is no text to show.</p>
              )
            ) : tab === 'Text' ? (
              <TextPanel key={document.processed_at} id={id} onShowPage={showPage} />
            ) : (
              <ChunksPanel
                key={document.processed_at}
                document={document}
                marked={markedChunk}
                onShowPage={showPage}
                onApply={reprocess}
              />
            )}
          </div>
        </section>
      </div>

      {deleting && (
        <DeleteDocument
          document={document}
          onClose={() => setDeleting(false)}
          onDeleted={() => navigate('/')}
        />
      )}
    </div>
  )
}
