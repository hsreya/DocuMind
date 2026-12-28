import { useState } from 'react'
import { Link } from 'react-router'

import { allDocuments, api } from '../api'
import { ConfirmDelete } from '../components/ConfirmDelete'
import { Loading, Notice } from '../components/ui'
import { plural } from '../format'
import { errorMessage, useLoad } from '../hooks'
import type { Collection, DocumentInfo } from '../types'

export function CollectionsPage() {
  const collections = useLoad(api.collections)
  const documents = useLoad(allDocuments)
  const [open, setOpen] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<Collection | null>(null)
  const error = collections.error ?? documents.error

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Collections</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Group documents to search only part of your library. A document can be in several
          collections.
        </p>
      </div>

      {error && <Notice kind="error">{errorMessage(error)}</Notice>}

      <NameForm
        label="New collection"
        button="Create"
        save={async (name) => {
          const created = await api.createCollection(name)
          await collections.reload()
          setOpen(created.id)
        }}
      />

      {(!collections.data || !documents.data) && !error && <Loading />}
      {collections.data?.length === 0 && (
        <p className="text-sm text-muted">There are no collections yet.</p>
      )}
      {collections.data && collections.data.length > 0 && documents.data && (
        <ul className="panel divide-y divide-line" aria-label="Collections">
          {collections.data.map((collection) => (
            <li key={collection.id} className="p-4">
              <div className="flex flex-wrap items-center gap-2">
                <div className="min-w-0 flex-1">
                  <h2 className="font-medium break-words">{collection.name}</h2>
                  <p className="text-sm text-muted">
                    {plural(collection.document_ids.length, 'document')}
                  </p>
                </div>
                {collection.document_ids.length > 0 && (
                  <Link className="btn" to={`/search?collection=${collection.id}`}>
                    Search in it
                  </Link>
                )}
                <button
                  className="btn"
                  aria-expanded={open === collection.id}
                  aria-label={`Edit ${collection.name}`}
                  onClick={() => setOpen(open === collection.id ? null : collection.id)}
                >
                  {open === collection.id ? 'Close' : 'Edit'}
                </button>
                <button
                  className="btn text-red-800"
                  aria-label={`Delete ${collection.name}`}
                  onClick={() => setDeleting(collection)}
                >
                  Delete
                </button>
              </div>
              {open === collection.id && (
                <Editor
                  collection={collection}
                  documents={documents.data!}
                  onSaved={collections.reload}
                />
              )}
            </li>
          ))}
        </ul>
      )}

      {deleting && (
        <ConfirmDelete
          title="Delete this collection?"
          remove={() => api.removeCollection(deleting.id)}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            setDeleting(null)
            void collections.reload()
          }}
        >
          “{deleting.name}” will be removed. Its documents stay in your library.
        </ConfirmDelete>
      )}
    </div>
  )
}

function NameForm({
  label,
  button,
  initial = '',
  save,
}: {
  label: string
  button: string
  initial?: string
  save: (name: string) => Promise<void>
}) {
  const [name, setName] = useState(initial)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  return (
    <form
      className="space-y-2"
      onSubmit={async (event) => {
        event.preventDefault()
        setBusy(true)
        setError(null)
        try {
          await save(name)
          if (!initial) setName('')
        } catch (reason) {
          setError(errorMessage(reason))
        }
        setBusy(false)
      }}
    >
      <div className="flex flex-wrap items-end gap-2 text-sm">
        <label className="grid min-w-52 gap-1">
          <span className="text-muted">{label}</span>
          <input
            className="field"
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <button className="btn" disabled={busy || !name.trim() || name.trim() === initial}>
          {button}
        </button>
      </div>
      {error && <Notice kind="error">{error}</Notice>}
    </form>
  )
}

function Editor({
  collection,
  documents,
  onSaved,
}: {
  collection: Collection
  documents: DocumentInfo[]
  onSaved: () => Promise<void>
}) {
  const [chosen, setChosen] = useState(() => new Set(collection.document_ids))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const changed =
    chosen.size !== collection.document_ids.length ||
    collection.document_ids.some((id) => !chosen.has(id))

  function toggle(id: string) {
    const next = new Set(chosen)
    if (!next.delete(id)) next.add(id)
    setChosen(next)
  }

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await api.setCollectionDocuments(collection.id, [...chosen])
      await onSaved()
    } catch (reason) {
      setError(errorMessage(reason))
    }
    setBusy(false)
  }

  return (
    <div className="mt-4 space-y-4 border-t border-line pt-4">
      <NameForm
        label="Name"
        button="Rename"
        initial={collection.name}
        key={collection.name}
        save={async (name) => {
          await api.renameCollection(collection.id, name)
          await onSaved()
        }}
      />
      {documents.length === 0 ? (
        <p className="text-sm text-muted">Your library is empty, so there is nothing to add.</p>
      ) : (
        <fieldset className="space-y-3">
          <legend className="text-sm text-muted">Documents in this collection</legend>
          <div className="max-h-80 overflow-y-auto rounded-md border border-line">
            {documents.map((document) => (
              <label
                key={document.id}
                className="flex items-center gap-2.5 px-3 py-2 text-sm hover:bg-canvas"
              >
                <input
                  type="checkbox"
                  className="size-4 shrink-0 accent-accent"
                  checked={chosen.has(document.id)}
                  onChange={() => toggle(document.id)}
                />
                <span className="min-w-0 truncate">{document.filename}</span>
              </label>
            ))}
          </div>
          <button type="button" className="btn btn-primary" disabled={!changed || busy} onClick={save}>
            Save documents
          </button>
        </fieldset>
      )}
      {error && <Notice kind="error">{error}</Notice>}
    </div>
  )
}
