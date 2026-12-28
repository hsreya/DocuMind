import type { FileType, SearchFilters, SearchMode, SearchRequest } from './types'

/** The search form. It lives in the address, so a search can be bookmarked and reopened. */
export interface SearchForm {
  q: string
  mode: SearchMode
  rerank: boolean
  collection: string
  document: string
  type: string
  from: string
  to: string
  section: string
  page_from: string
  page_to: string
}

export const FILTERS = [
  'collection',
  'document',
  'type',
  'from',
  'to',
  'section',
  'page_from',
  'page_to',
] as const

const MODES: SearchMode[] = ['hybrid', 'semantic', 'keyword']

export function readForm(params: URLSearchParams): SearchForm {
  const text = (name: string) => params.get(name) ?? ''
  return {
    q: text('q'),
    mode: MODES.find((mode) => mode === text('mode')) ?? 'hybrid',
    rerank: text('rerank') !== 'off',
    collection: text('collection'),
    document: text('document'),
    type: text('type'),
    from: text('from'),
    to: text('to'),
    section: text('section'),
    page_from: text('page_from'),
    page_to: text('page_to'),
  }
}

export function writeForm(form: SearchForm): URLSearchParams {
  const params = new URLSearchParams()
  if (form.q.trim()) params.set('q', form.q.trim())
  if (form.mode !== 'hybrid') params.set('mode', form.mode)
  if (!form.rerank) params.set('rerank', 'off')
  for (const name of FILTERS) if (form[name].trim()) params.set(name, form[name].trim())
  return params
}

/** Mirrors the checks of the API, so mistakes show before a request is made. */
export function checkForm(form: SearchForm): string | null {
  const pages = [form.page_from, form.page_to].filter(Boolean)
  if (pages.some((page) => !/^[1-9]\d{0,8}$/.test(page)))
    return 'Pages must be whole numbers from 1.'
  if (pages.length === 2 && Number(form.page_from) > Number(form.page_to))
    return 'The first page must not be after the last page.'
  if (form.from && form.to && form.from > form.to)
    return 'The first date must not be after the last date.'
  return null
}

/** Midnight at the start of a day in the reader's own time zone, as the API expects it. */
function startOfDay(date: string, daysLater = 0): string {
  const [year, month, day] = date.split('-').map(Number)
  return new Date(year!, month! - 1, day! + daysLater).toISOString()
}

export function toRequest(form: SearchForm): SearchRequest {
  const filters: SearchFilters = {}
  if (form.collection) filters.collection_ids = [form.collection]
  if (form.document) filters.document_ids = [form.document]
  if (form.type) filters.file_types = [form.type as FileType]
  if (form.from) filters.added_from = startOfDay(form.from)
  if (form.to) filters.added_before = startOfDay(form.to, 1)
  if (form.section) filters.section = form.section
  if (form.page_from) filters.page_from = Number(form.page_from)
  if (form.page_to) filters.page_to = Number(form.page_to)
  return { query: form.q, mode: form.mode, rerank: form.rerank, filters, context_tokens: 2000 }
}

/** Splits a text into parts, marking the searched words. Simple endings are matched too. */
export function highlight(text: string, terms: string[]): { text: string; marked: boolean }[] {
  if (terms.length === 0) return [{ text, marked: false }]
  const words = terms.map((term) => term.split(' ').join('[^\\p{L}\\p{N}]+')).join('|')
  const pattern = new RegExp(
    `(?<![\\p{L}\\p{N}])((?:${words})(?:s|es|ed|ing)?)(?![\\p{L}\\p{N}])`,
    'giu',
  )
  // split() with one group puts the matches at the odd places.
  return text
    .split(pattern)
    .map((part, place) => ({ text: part, marked: place % 2 === 1 }))
    .filter((part) => part.text)
}
