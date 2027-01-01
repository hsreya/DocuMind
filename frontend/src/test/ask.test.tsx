import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, expect, it, vi } from 'vitest'

import { api } from '../api'
import { App } from '../App'
import { markQuotes } from '../pages/AskPage'
import type { AnswerEvent } from '../types'
import { config } from './fixtures'

const passage = (number: number, text: string) => ({
  number,
  document_id: 'd1',
  document_name: 'policy.pdf',
  chunk_ids: [`c${number}`],
  chunk_index: number,
  text,
  section_path: [],
  page_start: 3,
  page_end: 4,
  line_start: null,
  line_end: null,
})

const sources: AnswerEvent = {
  type: 'sources',
  service: 'Fake',
  model: 'fake-model',
  variants: [],
  passages: [passage(1, 'Logs are kept for 400 days, always.'), passage(2, 'The canteen is open.')],
}
const citation = (change: object = {}): AnswerEvent => ({
  type: 'citation',
  passage: 1,
  verified: true,
  quote: 'kept for 400 days',
  chunk_index: 7,
  page: 4,
  line: null,
  ...change,
})
const done = (change: object = {}): AnswerEvent => ({
  type: 'done',
  status: 'answered',
  checks: { citations: 1, verified: 1, unknown_passages: 0, uncited_sentences: [] },
  timings_ms: { writing: 900 },
  ...change,
})

/** Answers the next question with these events, cut at odd places like a real network. */
function reply(events: AnswerEvent[], { open = false, status = 200 } = {}) {
  const bytes = new TextEncoder().encode(events.map((e) => JSON.stringify(e) + '\n').join(''))
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (_, init) => {
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (let i = 0; i < bytes.length; i += 50) controller.enqueue(bytes.slice(i, i + 50))
        init?.signal?.addEventListener('abort', () => controller.error(init.signal!.reason))
        if (!open) controller.close()
      },
    })
    return new Response(body, { status })
  })
}

async function ask() {
  render(
    <MemoryRouter initialEntries={['/ask']}>
      <App />
    </MemoryRouter>,
  )
  const button = await screen.findByRole('button', { name: 'Ask' })
  await screen.findByText(/are sent to Fake/)
  await userEvent.type(screen.getByLabelText('Question'), 'How long?')
  await userEvent.click(button)
}

beforeEach(() => {
  vi.spyOn(api, 'config').mockResolvedValue(config)
  vi.spyOn(api, 'collections').mockResolvedValue([])
  vi.spyOn(api, 'documents').mockResolvedValue({ items: [], total: 0 })
})

it('shows an answer with a source that can be checked', async () => {
  const fetch = reply([
    sources,
    { type: 'text', text: 'For 400 days – ' },
    { type: 'text', text: 'always. ' },
    citation(),
    done(),
  ])
  await ask()
  expect(await screen.findByText(/Every sentence has a source/)).toBeInTheDocument()
  expect(JSON.parse(fetch.mock.calls[0]![1]!.body as string)).toEqual({
    question: 'How long?',
    filters: {},
    rewrite: false,
  })
  expect(screen.getByRole('region', { name: 'Answer' })).toHaveTextContent('400 days – always.')
  await userEvent.click(screen.getByRole('button', { name: 'Source 1' }))
  const list = screen.getByRole('region', { name: 'Sources' })
  expect(within(list).getByText('kept for 400 days', { selector: 'mark' })).toBeInTheDocument()
  expect(within(list).getByRole('link', { name: 'Check the quote on page 4' })).toHaveAttribute(
    'href',
    '/documents/d1?page=4&chunk=7',
  )

  // The answer is still there after looking at another page, and was not asked for again.
  await userEvent.click(screen.getByRole('link', { name: 'Collections' }))
  await userEvent.click(screen.getByRole('link', { name: 'Ask' }))
  expect(screen.getByRole('button', { name: 'Source 1' })).toBeInTheDocument()
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('warns about sources that do not exist', async () => {
  reply([
    sources,
    { type: 'text', text: 'For ten years. ' },
    citation({ verified: false, quote: 'ten years', page: null, chunk_index: null }),
    done({
      status: 'unsupported',
      checks: {
        citations: 1,
        verified: 0,
        unknown_passages: 0,
        uncited_sentences: ['For ten years.'],
      },
    }),
  ])
  await ask()
  expect(await screen.findByRole('alert')).toHaveTextContent('Do not rely on this answer')
  expect(
    screen.getByRole('button', { name: 'Source 1, quote not found in the document' }),
  ).toBeInTheDocument()
  expect(screen.queryByText(/Check the quote/)).not.toBeInTheDocument()
})

it('names sentences without a source', async () => {
  const checks = { citations: 1, verified: 1, unknown_passages: 1, uncited_sentences: ['Trust me.'] }
  reply([sources, { type: 'text', text: 'Yes. ' }, citation(), done({ checks })])
  await ask()
  expect(await screen.findByText('Trust me.')).toBeInTheDocument()
  expect(screen.getByText(/1 source could not be found/)).toBeInTheDocument()
  expect(screen.queryByText(/Every sentence has a source/)).not.toBeInTheDocument()
})

it('says when the documents have no answer', async () => {
  reply([sources, done({ status: 'not_enough_evidence' })])
  await ask()
  expect(await screen.findByText(/do not contain enough evidence/)).toBeInTheDocument()
  expect(screen.getByText('The canteen is open.')).toBeVisible()
})

it('does not pass off half an answer as whole', async () => {
  reply([
    sources,
    { type: 'text', text: 'For 400' },
    { type: 'error', code: 'llm_interrupted', message: 'The connection ended.' },
  ])
  await ask()
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The connection ended. The text above is not complete and was not checked.',
  )
})

it('notices a stream that just ends', async () => {
  reply([sources, { type: 'text', text: 'For 400' }])
  await ask()
  expect(await screen.findByRole('alert')).toHaveTextContent('ended too early')
})

it('can be stopped', async () => {
  reply([sources, { type: 'text', text: 'For 400' }], { open: true })
  await ask()
  expect(await screen.findByText(/For 400/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
  expect(screen.getByText('Stopped.')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Ask' })).toBeEnabled()
})

it('explains a missing key', async () => {
  const language_model = { ...config.language_model, configured: false }
  vi.spyOn(api, 'config').mockResolvedValue({ ...config, language_model })
  render(
    <MemoryRouter initialEntries={['/ask']}>
      <App />
    </MemoryRouter>,
  )
  expect(await screen.findByText(/No key for Fake is set/)).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Question'), 'How long?')
  expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
})

it('marks quotes that overlap or are missing', () => {
  const marked = (text: string, ...quotes: string[]) =>
    markQuotes(text, quotes).map((part) => (part.quote === null ? part.text : `<${part.text}>`))
  expect(marked('a bb cc dd', 'bb cc', 'cc dd')).toEqual(['a ', '<bb cc>', '< dd>'])
  expect(marked('a bb cc', 'bb cc', 'bb')).toEqual(['a ', '<bb cc>'])
  expect(marked('a bb', 'zz')).toEqual(['a bb'])
})
