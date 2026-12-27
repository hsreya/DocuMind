import type {
  AppConfig,
  Block,
  ChunkingConfig,
  ChunkPage,
  DocumentInfo,
  IndexInfo,
  NearestChunk,
  Page,
} from './types'

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message)
  }
}

const OFFLINE = new ApiError('offline', 'The server cannot be reached. Check that it is running.')

function toError(body: string): ApiError {
  try {
    const { error } = JSON.parse(body)
    if (error?.code) return new ApiError(error.code, error.message, error.details)
  } catch {
    // Not JSON: the development proxy answers this way when the API is down.
  }
  return OFFLINE
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw OFFLINE
  }
  if (!response.ok) throw toError(await response.text())
  return (response.status === 204 ? undefined : await response.json()) as T
}

const post = (body?: unknown): RequestInit => ({
  method: 'POST',
  ...(body === undefined
    ? {}
    : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
})

const page = (limit: number, offset: number) => `limit=${limit}&offset=${offset}`

export const api = {
  config: () => request<AppConfig>('/config'),

  documents: (query: { q?: string; status?: string; limit: number; offset: number }) => {
    const params = new URLSearchParams(page(query.limit, query.offset))
    if (query.q) params.set('q', query.q)
    if (query.status) params.set('status', query.status)
    return request<Page<DocumentInfo>>(`/documents?${params}`)
  },
  document: (id: string) => request<DocumentInfo>(`/documents/${id}`),
  remove: (id: string) => request<void>(`/documents/${id}`, { method: 'DELETE' }),
  reprocess: (id: string, chunking?: ChunkingConfig) =>
    request<DocumentInfo>(`/documents/${id}/reprocess`, post(chunking && { chunking })),

  blocks: (id: string, limit: number, offset: number) =>
    request<Page<Block>>(`/documents/${id}/blocks?${page(limit, offset)}`),
  chunks: (id: string, limit: number, offset: number) =>
    request<ChunkPage>(`/documents/${id}/chunks?${page(limit, offset)}`),
  previewChunks: (id: string, config: ChunkingConfig, limit: number, offset: number) =>
    request<ChunkPage>(`/documents/${id}/chunks/preview?${page(limit, offset)}`, post(config)),

  index: () => request<IndexInfo>('/index'),
  nearest: (text: string) =>
    request<{ items: NearestChunk[]; took_ms: number }>('/index/nearest', post({ text, limit: 5 })),
  retryIndex: () => request<{ queued: number }>('/index/retry', post()),

  fileUrl: (id: string) => `/api/documents/${id}/file`,
}

/** fetch() cannot report upload progress, so this uses XMLHttpRequest. */
export function uploadFile(
  file: File,
  onProgress: (fraction: number) => void,
): Promise<DocumentInfo> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/documents/upload')
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onload = () =>
      xhr.status < 300 ? resolve(JSON.parse(xhr.responseText)) : reject(toError(xhr.responseText))
    xhr.onerror = () => reject(OFFLINE)
    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
}
