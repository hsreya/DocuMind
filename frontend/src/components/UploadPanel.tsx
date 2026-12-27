import { Check, CircleAlert, Upload, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router'

import { ApiError, uploadFile } from '../api'
import { formatBytes } from '../format'
import { errorMessage } from '../hooks'
import type { AppConfig } from '../types'

interface Item {
  key: number
  file: File
  state: 'waiting' | 'uploading' | 'done' | 'failed'
  progress: number
  message?: string
  existingId?: string
}

const PARALLEL_UPLOADS = 2

export function checkFile(file: File, config: AppConfig): string | null {
  const name = file.name.toLowerCase()
  if (!config.extensions.some((extension) => name.endsWith(extension)))
    return `This type is not supported. Use ${config.extensions.join(', ')}.`
  if (file.size === 0) return 'The file is empty.'
  if (file.size > config.max_upload_mb * 1024 * 1024)
    return `The file is larger than ${config.max_upload_mb} MB.`
  return null
}

export function UploadPanel({
  config,
  onUploaded,
}: {
  config: AppConfig
  onUploaded: () => void
}) {
  const [items, setItems] = useState<Item[]>([])
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const nextKey = useRef(0)
  const queue = useRef<Item[]>([])
  const running = useRef(0)

  const patch = (key: number, change: Partial<Item>) =>
    setItems((current) => current.map((i) => (i.key === key ? { ...i, ...change } : i)))

  async function send(item: Item) {
    patch(item.key, { state: 'uploading' })
    try {
      await uploadFile(item.file, (progress) => patch(item.key, { progress }))
      patch(item.key, { state: 'done', progress: 1 })
      onUploaded()
    } catch (error) {
      const existingId = error instanceof ApiError ? error.details.document_id : undefined
      patch(item.key, {
        state: 'failed',
        message: errorMessage(error),
        existingId: typeof existingId === 'string' ? existingId : undefined,
      })
    }
  }

  function pump() {
    while (running.current < PARALLEL_UPLOADS && queue.current.length > 0) {
      running.current++
      void send(queue.current.shift()!).finally(() => {
        running.current--
        pump()
      })
    }
  }

  function add(files: File[]) {
    const added = files.map((file): Item => {
      const problem = checkFile(file, config)
      return {
        key: nextKey.current++,
        file,
        state: problem ? 'failed' : 'waiting',
        progress: 0,
        message: problem ?? undefined,
      }
    })
    setItems((current) => [...current.filter((item) => item.state !== 'done'), ...added])
    queue.current.push(...added.filter((item) => item.state === 'waiting'))
    pump()
  }

  return (
    <section aria-label="Upload documents">
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false)
        }}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          add([...event.dataTransfer.files])
        }}
        className={`flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed px-5 py-6 ${
          dragging ? 'border-accent bg-accent-soft' : 'border-stone-400 bg-white'
        }`}
      >
        <div>
          <p className="font-medium">Drop files here to add them</p>
          <p className="mt-1 text-sm text-muted">
            PDF, Word (.docx), text or Markdown, up to {config.max_upload_mb} MB each
          </p>
        </div>
        <button className="btn btn-primary" onClick={() => input.current?.click()}>
          <Upload className="size-4" aria-hidden />
          Choose files
        </button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          aria-label="Choose files"
          accept={config.extensions.join(',')}
          onChange={(event) => {
            add([...(event.target.files ?? [])])
            event.target.value = ''
          }}
        />
      </div>

      {items.length > 0 && (
        <ul className="panel mt-3 divide-y divide-line" aria-label="Uploads">
          {items.map((item) => (
            <li key={item.key} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              {item.state === 'done' && <Check className="size-4 text-accent" aria-hidden />}
              {item.state === 'failed' && (
                <CircleAlert className="size-4 shrink-0 text-red-700" aria-hidden />
              )}
              <span className="min-w-0 flex-1 truncate">{item.file.name}</span>
              {item.state === 'failed' ? (
                <span className="text-red-800">
                  {item.message}{' '}
                  {item.existingId && (
                    <Link to={`/documents/${item.existingId}`} className="underline">
                      Open it
                    </Link>
                  )}
                </span>
              ) : item.state === 'done' ? (
                <span className="text-muted">Uploaded</span>
              ) : (
                <>
                  <progress
                    className="h-1.5 w-32 accent-accent"
                    value={item.progress}
                    aria-label={`Uploading ${item.file.name}`}
                  />
                  <span className="w-16 text-right text-muted">{formatBytes(item.file.size)}</span>
                </>
              )}
              {(item.state === 'failed' || item.state === 'done') && (
                <button
                  className="rounded p-1 text-muted hover:bg-canvas"
                  aria-label={`Hide ${item.file.name}`}
                  onClick={() => setItems((all) => all.filter((i) => i.key !== item.key))}
                >
                  <X className="size-4" aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
