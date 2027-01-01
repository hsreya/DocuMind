import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as apiModule from '../api'
import { App } from '../App'
import { checkChunking } from '../components/ChunksPanel'
import { displayStatus } from '../components/ui'
import { MarkdownTable } from '../components/MarkdownTable'
import { formatLocation } from '../format'
import { checkForm, highlight, readForm, toRequest, writeForm } from '../search'
import type { Chunk, Collection, DocumentInfo, IndexInfo, SearchHit, SearchResponse } from '../types'
import { config, makeDocument } from './fixtures'

const { api, ApiError } = apiModule

const open = (path = '/') =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )

const library = (...items: DocumentInfo[]) =>
  vi.spyOn(api, 'documents').mockResolvedValue({ items, total: items.length })

const chunk = (change: Partial<Chunk>): Chunk => ({
  chunk_id: 'c1',
  index: 0,
  text: 'Report within 24 hours.',
  context: '3 Incidents',
  page_start: 3,
  page_end: 3,
  line_start: null,
  line_end: null,
  section_path: ['3 Incidents'],
  token_count: 6,
  ...change,
})

const chunkPage = (items: Chunk[], chunking = config.chunking) => ({
  items,
  total: items.length,
  stats: { count: items.length, min_tokens: 6, median_tokens: 6, max_tokens: 6 },
  chunking,
})

beforeEach(() => {
  vi.spyOn(api, 'config').mockResolvedValue(config)
  vi.spyOn(api, 'collections').mockResolvedValue([])
})

describe('library', () => {
  it('shows an empty state', async () => {
    library()
    open()
    expect(await screen.findByText(/Your library is empty/)).toBeInTheDocument()
  })

  it('explains why a document failed', async () => {
    library(makeDocument({ status: 'failed', error_message: 'The PDF needs a password.' }))
    open()
    expect(await screen.findByText('The PDF needs a password.')).toBeInTheDocument()
  })

  it('says when the server is down and can try again', async () => {
    const load = vi
      .spyOn(api, 'documents')
      .mockRejectedValueOnce(new ApiError('offline', 'The server cannot be reached.'))
      .mockResolvedValue({ items: [makeDocument()], total: 1 })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('policy.pdf')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('keeps checking until processing is finished', async () => {
    vi.spyOn(api, 'documents')
      .mockResolvedValueOnce({ items: [makeDocument({ status: 'processing' })], total: 1 })
      .mockResolvedValue({ items: [makeDocument()], total: 1 })
    open()
    const list = await screen.findByRole('region', { name: 'Documents' })
    expect(within(list).getByText('Processing', { selector: 'span' })).toBeInTheDocument()
    await waitFor(
      () => expect(within(list).getByText('Ready', { selector: 'span' })).toBeInTheDocument(),
      { timeout: 3000 },
    )
  })

  it('deletes only after confirmation', async () => {
    library(makeDocument())
    const remove = vi.spyOn(api, 'remove').mockResolvedValue()
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Delete policy.pdf' }))
    expect(remove).not.toHaveBeenCalled()
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }),
    )
    expect(remove).toHaveBeenCalledWith('d1')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})

describe('upload', () => {
  const choose = async (...files: File[]) =>
    userEvent.upload(await screen.findByLabelText('Choose files', { selector: 'input' }), files, {
      applyAccept: false,
    })

  it('sends good files and refuses bad ones before sending', async () => {
    library()
    const send = vi.spyOn(apiModule, 'uploadFile').mockResolvedValue(makeDocument())
    open()
    await choose(
      new File(['x'], 'ok.TXT'),
      new File(['x'], 'bad.exe'),
      new File([], 'empty.txt'),
      new File(['x'.repeat(1024 * 1024 + 1)], 'big.txt'),
    )
    expect(await screen.findByText('Uploaded')).toBeInTheDocument()
    expect(send).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/type is not supported/)).toBeInTheDocument()
    expect(screen.getByText('The file is empty.')).toBeInTheDocument()
    expect(screen.getByText('The file is larger than 1 MB.')).toBeInTheDocument()
  })

  it('links a duplicate to the existing document', async () => {
    library()
    vi.spyOn(apiModule, 'uploadFile').mockRejectedValue(
      new ApiError('duplicate_document', 'Already in your library.', { document_id: 'd9' }),
    )
    open()
    await choose(new File(['x'], 'a.txt'))
    expect(await screen.findByRole('link', { name: 'Open it' })).toHaveAttribute(
      'href',
      '/documents/d9',
    )
  })
})

describe('document', () => {
  beforeEach(() => {
    vi.spyOn(api, 'document').mockResolvedValue(makeDocument())
    vi.spyOn(api, 'blocks').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(api, 'chunks').mockResolvedValue(chunkPage([chunk({})]))
  })

  it('opens the cited page of the original', async () => {
    open('/documents/d1')
    await userEvent.click(await screen.findByRole('tab', { name: 'Chunks' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Page 3' }))
    expect(screen.getByTitle('policy.pdf, page 3')).toHaveAttribute(
      'src',
      '/api/documents/d1/file#page=3',
    )
  })

  it('previews chunk settings and saves them only on request', async () => {
    const wanted = { strategy: 'fixed' as const, chunk_size: 350, chunk_overlap: 50 }
    const preview = vi
      .spyOn(api, 'previewChunks')
      .mockResolvedValue(chunkPage([chunk({ text: 'Preview text' })], wanted))
    const reprocess = vi.spyOn(api, 'reprocess').mockResolvedValue(makeDocument())
    open('/documents/d1')
    await userEvent.click(await screen.findByRole('tab', { name: 'Chunks' }))
    await userEvent.selectOptions(screen.getByLabelText('Method'), 'fixed')
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))
    expect(await screen.findByText('Preview text')).toBeInTheDocument()
    expect(preview).toHaveBeenCalledWith('d1', wanted, 50, 0)
    expect(reprocess).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(reprocess).toHaveBeenCalledWith('d1', wanted)
  })

  it('opens a linked passage and its page', async () => {
    const chunks = vi.spyOn(api, 'chunks').mockResolvedValue(chunkPage([chunk({ index: 72 })]))
    vi.spyOn(api, 'document').mockResolvedValue(makeDocument({ chunk_count: 90 }))
    open('/documents/d1?page=3&chunk=72')
    expect(await screen.findByTitle('policy.pdf, page 3')).toBeInTheDocument()
    expect(chunks).toHaveBeenCalledWith('d1', 50, 50)
    expect(await screen.findByRole('listitem', { current: true })).toHaveTextContent('#73')
  })

  it('says when a document does not exist', async () => {
    vi.spyOn(api, 'document').mockRejectedValue(new ApiError('document_not_found', 'x'))
    open('/documents/nope')
    expect(await screen.findByText(/does not exist or was deleted/)).toBeInTheDocument()
  })
})

describe('search', () => {
  const hit = (change: Partial<SearchHit>): SearchHit => ({
    ...chunk({ text: 'Incidents are reported within 24 hours.', index: 4 }),
    document_id: 'd1',
    document_name: 'policy.pdf',
    semantic: { rank: 2, score: 0.7 },
    keyword: null,
    fused_score: 0.03,
    relevance: 0.914,
    ...change,
  })
  const response = (...items: SearchHit[]): SearchResponse => ({
    items,
    diagnostics: {
      mode: 'hybrid',
      reranked: true,
      keywords: ['incident', 'deadline'],
      semantic_candidates: 50,
      keyword_candidates: 7,
      timings_ms: { semantic: 20.4, keyword: 0.9, rerank: 400 },
    },
    context: {
      passages: [
        {
          number: 1,
          document_id: 'd1',
          document_name: 'policy.pdf',
          chunk_ids: ['c1', 'c2'],
          chunk_index: 4,
          text: 'Two joined chunks.',
          section_path: [],
          page_start: 3,
          page_end: 4,
          line_start: null,
          line_end: null,
        },
      ],
      token_count: 640,
      duplicates: 1,
      over_budget: 0,
    },
  })

  beforeEach(() => {
    library(makeDocument())
  })

  it('shows results that link to their passage and explain their place', async () => {
    const search = vi.spyOn(api, 'search').mockResolvedValue(
      response(hit({}), hit({ chunk_id: 'c2', index: 5, semantic: null, keyword: { rank: 1, score: 3 } })),
    )
    open('/search')
    await userEvent.type(screen.getByLabelText('Question or keywords'), 'incident deadline{Enter}')
    const links = await screen.findAllByRole('link', { name: 'policy.pdf, page 3' })
    expect(links[0]).toHaveAttribute('href', '/documents/d1?page=3&chunk=4')
    expect(screen.getByText('Relevance 0.91 · Meaning: place 2 · Words: not found')).toBeVisible()
    expect(screen.getByText('Relevance 0.91 · Meaning: not found · Words: place 1')).toBeVisible()
    expect(screen.getAllByText('Incidents', { selector: 'mark' })).toHaveLength(1)
    expect(search).toHaveBeenCalledTimes(1)
    expect(search.mock.calls[0]![0]).toMatchObject({ query: 'incident deadline', mode: 'hybrid' })

    await userEvent.click(screen.getByRole('tab', { name: 'Passages for an answer' }))
    expect(screen.getByText('Two joined chunks.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'policy.pdf, pages 3–4' })).toHaveAttribute(
      'href',
      '/documents/d1?page=3&chunk=4',
    )
  })

  it('searches again when a choice changes, and reads the address', async () => {
    const search = vi.spyOn(api, 'search').mockResolvedValue(response())
    open('/search?q=deadline&type=pdf&page_from=2')
    expect(await screen.findByText(/Try fewer filters/)).toBeInTheDocument()
    expect(search.mock.lastCall![0]).toMatchObject({
      rerank: true,
      filters: { file_types: ['pdf'], page_from: 2 },
    })
    await userEvent.click(screen.getByLabelText('Rerank the results'))
    await waitFor(() => expect(search).toHaveBeenCalledTimes(2))
    expect(search.mock.lastCall![0]).toMatchObject({ rerank: false })
  })

  it('does not send impossible filters', async () => {
    const search = vi.spyOn(api, 'search').mockResolvedValue(response())
    open('/search?q=deadline&page_from=5&page_to=2')
    expect((await screen.findAllByText(/first page must not be after/)).length).toBeGreaterThan(0)
    expect(search).not.toHaveBeenCalled()
  })

  it('says what is wrong when the search fails', async () => {
    vi.spyOn(api, 'search').mockRejectedValue(
      new ApiError('reranker_unavailable', 'The reranking model could not be loaded.'),
    )
    open('/search?q=deadline')
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be loaded')
  })

  it('keeps the form in the address and checks it', () => {
    const read = (query: string) => readForm(new URLSearchParams(query))
    const query = 'q=a+b&mode=keyword&rerank=off&section=Fees&page_from=3'
    expect(writeForm(read(query)).toString()).toBe(query)
    expect(read('mode=nonsense').mode).toBe('hybrid')
    expect(checkForm(read('page_from=2&page_to=10'))).toBeNull()
    expect(checkForm(read('page_from=x'))).toMatch(/whole numbers/)
    expect(checkForm(read('from=2026-02-01&to=2026-01-01'))).toMatch(/first date/)
    // One day, from midnight to midnight in local time.
    const { filters } = toRequest(read('q=a&from=2026-01-31&to=2026-01-31'))
    expect(new Date(filters.added_from!)).toEqual(new Date(2026, 0, 31))
    expect(new Date(filters.added_before!)).toEqual(new Date(2026, 1, 1))
  })

  it('marks whole words only', () => {
    const marked = (text: string, ...terms: string[]) =>
      highlight(text, terms)
        .filter((part) => part.marked)
        .map((part) => part.text)
    expect(marked('Fee, fees and coffee', 'fee')).toEqual(['Fee', 'fees'])
    expect(marked('see 14 CFR 25.1581', '14 cfr', '25')).toEqual(['14 CFR', '25'])
    expect(marked('Nothing', 'x')).toEqual([])
  })
})

describe('collections', () => {
  const collection = (change: Partial<Collection> = {}): Collection => ({
    id: 'k1',
    name: 'Policies',
    document_ids: [],
    created_at: '2026-01-01T10:00:00Z',
    ...change,
  })

  it('creates a collection and puts documents in it', async () => {
    library(makeDocument())
    const load = vi.spyOn(api, 'collections').mockResolvedValueOnce([])
    load.mockResolvedValue([collection()])
    const create = vi.spyOn(api, 'createCollection').mockResolvedValue(collection())
    const save = vi.spyOn(api, 'setCollectionDocuments').mockResolvedValue(collection())
    open('/collections')
    await userEvent.type(await screen.findByLabelText('New collection'), 'Policies{Enter}')
    expect(create).toHaveBeenCalledWith('Policies')
    await userEvent.click(await screen.findByLabelText('policy.pdf'))
    await userEvent.click(screen.getByRole('button', { name: 'Save documents' }))
    expect(save).toHaveBeenCalledWith('k1', ['d1'])
  })

  it('shows why a name is refused', async () => {
    library()
    vi.spyOn(api, 'createCollection').mockRejectedValue(
      new ApiError('name_taken', 'Another collection already has this name.'),
    )
    open('/collections')
    await userEvent.type(await screen.findByLabelText('New collection'), 'Policies{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('already has this name')
  })

  it('deletes after confirmation and says that documents stay', async () => {
    library(makeDocument())
    vi.spyOn(api, 'collections').mockResolvedValue([collection()])
    const remove = vi.spyOn(api, 'removeCollection').mockResolvedValue()
    open('/collections')
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Policies' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('documents stay in your library')
    expect(remove).not.toHaveBeenCalled()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(remove).toHaveBeenCalledWith('k1')
  })

  it('filters the library', async () => {
    const load = library(makeDocument())
    vi.spyOn(api, 'collections').mockResolvedValue([collection()])
    open()
    await userEvent.selectOptions(await screen.findByLabelText('Collection'), 'Policies')
    await waitFor(() =>
      expect(load).toHaveBeenLastCalledWith(expect.objectContaining({ collection: 'k1' })),
    )
  })
})

describe('index', () => {
  const info: IndexInfo = {
    embedding_model: 'BAAI/bge-small-en-v1.5',
    reranker_model: 'cross-encoder/ms-marco-MiniLM-L6-v2',
    model_key: 'BAAI/bge-small-en-v1.5@1',
    dimensions: 384,
    max_chunk_tokens: 510,
    vectors: 2,
    documents: { pending: 0, indexing: 0, indexed: 1, failed: 0 },
  }

  it('can retry documents that failed', async () => {
    vi.spyOn(api, 'index').mockResolvedValue({
      ...info,
      documents: { ...info.documents, failed: 2 },
    })
    const retry = vi.spyOn(api, 'retryIndex').mockResolvedValue({ queued: 2 })
    open('/index')
    await userEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(retry).toHaveBeenCalled()
  })

  it('shows one status for reading and indexing', () => {
    const status = (change: Partial<DocumentInfo>) => displayStatus(makeDocument(change))
    expect(status({})).toBe('ready')
    expect(status({ index_status: 'pending' })).toBe('indexing')
    expect(status({ index_status: 'failed' })).toBe('not_indexed')
    expect(status({ status: 'failed', index_status: 'pending' })).toBe('failed')
  })
})

describe('helpers', () => {
  const none = { page_start: null, page_end: null, line_start: null, line_end: null }

  it('never invents a location', () => {
    expect(formatLocation(none)).toBeNull()
    expect(formatLocation({ ...none, page_start: 2, page_end: 3 })).toBe('Pages 2–3')
    expect(formatLocation({ ...none, line_start: 5, line_end: 5 })).toBe('Line 5')
  })

  it('checks chunk settings', () => {
    expect(checkChunking(config.chunking, 510)).toBeNull()
    expect(checkChunking({ ...config.chunking, chunk_size: Number.NaN }, 510)).not.toBeNull()
    expect(checkChunking({ ...config.chunking, chunk_overlap: 200 }, 510)).not.toBeNull()
    expect(checkChunking({ ...config.chunking, chunk_size: 511 }, 510)).toMatch(/50 and 510/)
  })

  it('shows table cells as text, including escaped pipes and HTML', () => {
    render(<MarkdownTable text={'| A | B |\n| --- | --- |\n| x \\| y | <b>z</b> |'} />)
    expect(screen.getByRole('cell', { name: 'x | y' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '<b>z</b>' })).toBeInTheDocument()
  })
})
