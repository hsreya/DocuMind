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
import type { Chunk, DocumentInfo, IndexInfo } from '../types'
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

  it('says when a document does not exist', async () => {
    vi.spyOn(api, 'document').mockRejectedValue(new ApiError('document_not_found', 'x'))
    open('/documents/nope')
    expect(await screen.findByText(/does not exist or was deleted/)).toBeInTheDocument()
  })
})

describe('index', () => {
  const info: IndexInfo = {
    embedding_model: 'BAAI/bge-small-en-v1.5',
    model_key: 'BAAI/bge-small-en-v1.5@1',
    dimensions: 384,
    max_chunk_tokens: 510,
    vectors: 2,
    documents: { pending: 0, indexing: 0, indexed: 1, failed: 0 },
  }

  it('finds the closest chunks and links to their document', async () => {
    vi.spyOn(api, 'index').mockResolvedValue(info)
    const nearest = vi.spyOn(api, 'nearest').mockResolvedValue({
      items: [{ ...chunk({}), document_id: 'd1', document_name: 'policy.pdf', similarity: 0.812 }],
      took_ms: 12,
    })
    open('/index')
    await userEvent.type(await screen.findByLabelText('Text to compare'), 'incident deadline')
    await userEvent.click(screen.getByRole('button', { name: 'Find closest chunks' }))
    expect(await screen.findByText('0.812')).toBeInTheDocument()
    expect(nearest).toHaveBeenCalledWith('incident deadline')
    expect(screen.getByRole('link', { name: 'policy.pdf' })).toHaveAttribute(
      'href',
      '/documents/d1',
    )
  })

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
