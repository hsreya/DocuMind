import type {
  AnswerEvent,
  AnswerRequest,
  AppConfig,
  Block,
  ChunkingConfig,
  ChunkPage,
  Collection,
  DocumentInfo,
  IndexInfo,
  Page,
  SearchRequest,
  SearchResponse,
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

async function call(path: string, init?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw OFFLINE
  }
  if (!response.ok) throw toError(await response.text())
  return response
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await call(path, init)
  return (response.status === 204 ? undefined : await response.json()) as T
}

const send = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined
    ? {}
    : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
})
const post = (body?: unknown) => send('POST', body)

const page = (limit: number, offset: number) => `limit=${limit}&offset=${offset}`

export const api = {
  config: () => request<AppConfig>('/config'),

  documents: (query: {
    q?: string
    status?: string
    collection?: string
    limit: number
    offset: number
  }) => {
    const params = new URLSearchParams(page(query.limit, query.offset))
    if (query.q) params.set('q', query.q)
    if (query.status) params.set('status', query.status)
    if (query.collection) params.set('collection_id', query.collection)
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
  retryIndex: () => request<{ queued: number }>('/index/retry', post()),

  search: (body: SearchRequest) => request<SearchResponse>('/search', post(body)),

  collections: async () => (await request<{ items: Collection[] }>('/collections')).items,
  createCollection: (name: string) => request<Collection>('/collections', post({ name })),
  renameCollection: (id: string, name: string) =>
    request<Collection>(`/collections/${id}`, send('PATCH', { name })),
  setCollectionDocuments: (id: string, documentIds: string[]) =>
    request<Collection>(
      `/collections/${id}/documents`,
      send('PUT', { document_ids: documentIds }),
    ),
  removeCollection: (id: string) => request<void>(`/collections/${id}`, { method: 'DELETE' }),

  fileUrl: (id: string) => `/api/documents/${id}/file`,
}

/** Asks a question. The answer arrives as one JSON object per line while it is written. */
export async function* ask(body: AnswerRequest, signal: AbortSignal): AsyncGenerator<AnswerEvent> {
  const response = await call('/answers', { ...post(body), signal })
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let rest = ''
  for (;;) {
    let chunk: ReadableStreamReadResult<string>
    try {
      chunk = await reader.read()
    } catch (error) {
      if (signal.aborted) throw error
      throw OFFLINE
    }
    if (chunk.done) return
    const lines = (rest + chunk.value).split('\n')
    rest = lines.pop()!
    for (const line of lines) if (line) yield JSON.parse(line) as AnswerEvent
  }
}

/** Every document, for lists to choose from. The API returns them in pages. */
export async function allDocuments(): Promise<DocumentInfo[]> {
  const items: DocumentInfo[] = []
  for (;;) {
    const { items: more, total } = await api.documents({ limit: 200, offset: items.length })
    items.push(...more)
    if (more.length === 0 || items.length >= total) return items
  }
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
