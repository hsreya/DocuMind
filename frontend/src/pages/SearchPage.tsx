import { Search } from 'lucide-react'
import { useCallback, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { allDocuments, api } from '../api'
import { Loading, Notice } from '../components/ui'
import { formatLocation, formatMs, plural } from '../format'
import { errorMessage, useLoad } from '../hooks'
import { checkForm, FILTERS, highlight, readForm, toRequest, writeForm } from '../search'
import type { SearchForm } from '../search'
import type { Passage, SearchHit, SearchMode, SearchResponse } from '../types'

const MODES: Record<SearchMode, string> = {
  hybrid: 'Meaning and words',
  semantic: 'Meaning only',
  keyword: 'Words only',
}

const STAGES: Record<string, string> = {
  semantic: 'Search by meaning',
  keyword: 'Search by words',
  rerank: 'Reranking',
}

export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const [form, setForm] = useState(() => readForm(params))
  const [seen, setSeen] = useState(params)
  if (seen !== params) {
    // The address changed, for example with the back button.
    setSeen(params)
    setForm(readForm(params))
  }

  const documents = useLoad(allDocuments)
  const collections = useLoad(api.collections)
  const [showFilters, setShowFilters] = useState(() => FILTERS.some((name) => params.has(name)))
  const active = FILTERS.filter((name) => form[name]).length
  const problem = checkForm(form)
  const applied = readForm(params)

  function run(next: SearchForm) {
    if (next.q.trim() && !checkForm(next)) setParams(writeForm(next))
  }
  /** Choices apply at once. Typed text waits for Enter or the button. */
  function choose(change: Partial<SearchForm>) {
    const next = { ...form, ...change }
    setForm(next)
    run(next)
  }
  const type = (change: Partial<SearchForm>) => setForm({ ...form, ...change })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Search</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Find passages in your documents. Put words in double quotes to look for an exact phrase.
        </p>
      </div>

      <form
        className="panel"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          run(form)
        }}
      >
        <div className="space-y-3 p-4">
          <div className="flex flex-wrap gap-2">
            <label className="relative min-w-60 flex-1">
              <Search className="absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
              <input
                type="search"
                className="field w-full pl-8"
                aria-label="Question or keywords"
                placeholder="Ask a question or type keywords"
                maxLength={1000}
                value={form.q}
                onChange={(event) => type({ q: event.target.value })}
              />
            </label>
            <button className="btn btn-primary" disabled={!form.q.trim() || problem !== null}>
              Search
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
            <label className="flex items-center gap-2">
              <span className="text-muted">Search by</span>
              <select
                className="field"
                value={form.mode}
                onChange={(event) => choose({ mode: event.target.value as SearchMode })}
              >
                {Object.entries(MODES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label
              className="flex items-center gap-2"
              title="A second model reads the question and the best passages together. More accurate, but slower."
            >
              <input
                type="checkbox"
                className="size-4 accent-accent"
                checked={form.rerank}
                onChange={(event) => choose({ rerank: event.target.checked })}
              />
              Rerank the results
            </label>
            <button
              type="button"
              className="font-medium text-accent underline-offset-2 hover:underline"
              aria-expanded={showFilters}
              onClick={() => setShowFilters(!showFilters)}
            >
              {active ? `Filters (${active})` : 'Filters'}
            </button>
          </div>
        </div>

        {showFilters && (
          <div className="grid gap-3 border-t border-line p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <Choice
              label="Collection"
              all="All collections"
              value={form.collection}
              options={(collections.data ?? []).map(({ id, name }) => [id, name])}
              onChange={(collection) => choose({ collection })}
            />
            <Choice
              label="Document"
              all="All documents"
              value={form.document}
              options={(documents.data ?? []).map(({ id, filename }) => [id, filename])}
              onChange={(document) => choose({ document })}
            />
            <Choice
              label="File type"
              all="All types"
              value={form.type}
              options={[
                ['pdf', 'PDF'],
                ['docx', 'Word'],
                ['md', 'Markdown'],
                ['txt', 'Text'],
              ]}
              onChange={(value) => choose({ type: value })}
            />
            <Labelled label="Section name contains">
              <input
                className="field w-full"
                maxLength={200}
                value={form.section}
                onChange={(event) => type({ section: event.target.value })}
              />
            </Labelled>
            <Labelled label="Added from">
              <input
                type="date"
                className="field w-full"
                value={form.from}
                onChange={(event) => type({ from: event.target.value })}
              />
            </Labelled>
            <Labelled label="Added until">
              <input
                type="date"
                className="field w-full"
                value={form.to}
                onChange={(event) => type({ to: event.target.value })}
              />
            </Labelled>
            <Labelled label="From page (PDF)">
              <input
                inputMode="numeric"
                className="field w-full"
                value={form.page_from}
                onChange={(event) => type({ page_from: event.target.value.trim() })}
              />
            </Labelled>
            <Labelled label="To page (PDF)">
              <input
                inputMode="numeric"
                className="field w-full"
                value={form.page_to}
                onChange={(event) => type({ page_to: event.target.value.trim() })}
              />
            </Labelled>
            {problem && (
              <p className="text-red-800 sm:col-span-full" role="alert">
                {problem}
              </p>
            )}
            {active > 0 && (
              <button
                type="button"
                className="justify-self-start font-medium text-accent hover:underline"
                onClick={() =>
                  choose(Object.fromEntries(FILTERS.map((name) => [name, ''])))
                }
              >
                Clear filters
              </button>
            )}
          </div>
        )}
      </form>

      {applied.q &&
        (checkForm(applied) ? (
          <Notice kind="error">{checkForm(applied)}</Notice>
        ) : (
          <Results key={params.toString()} form={applied} />
        ))}
    </div>
  )
}

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="grid min-w-0 gap-1">
      <span className="text-muted">{label}</span>
      {children}
    </label>
  )
}

function Choice({
  label,
  all,
  value,
  options,
  onChange,
}: {
  label: string
  all: string
  value: string
  options: [string, string][]
  onChange: (value: string) => void
}) {
  const known = options.some(([id]) => id === value)
  return (
    <Labelled label={label}>
      <select
        className="field w-full"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">{all}</option>
        {value && !known && <option value={value}>Not in your library</option>}
        {options.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
    </Labelled>
  )
}

function Results({ form }: { form: SearchForm }) {
  const [request] = useState(() => toRequest(form))
  const { data, error } = useLoad(useCallback(() => api.search(request), [request]))
  const [view, setView] = useState<'results' | 'context'>('results')

  if (error) return <Notice kind="error">{errorMessage(error)}</Notice>
  if (!data) return <Loading label="Searching. The first search after a start takes longer." />
  if (data.items.length === 0)
    return (
      <p className="text-sm text-muted">
        Nothing was found.{' '}
        {FILTERS.some((name) => form[name])
          ? 'Try fewer filters.'
          : 'Try other words, or add documents to your library.'}
      </p>
    )

  return (
    <section className="panel overflow-hidden" aria-label="Search results">
      <div className="flex flex-wrap items-center gap-x-1 border-b border-line px-2" role="tablist">
        {(
          [
            ['results', 'Results'],
            ['context', 'Passages for an answer'],
          ] as const
        ).map(([name, label]) => (
          <button
            key={name}
            role="tab"
            aria-selected={view === name}
            onClick={() => setView(name)}
            className={`-mb-px border-b-2 px-3 py-2.5 text-sm font-medium ${
              view === name
                ? 'border-accent text-accent'
                : 'border-transparent text-muted hover:text-ink'
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {view === 'results' ? (
          <ol className="divide-y divide-line">
            {data.items.map((hit, place) => (
              <Result key={hit.chunk_id} hit={hit} place={place + 1} result={data} />
            ))}
          </ol>
        ) : (
          <Context result={data} />
        )}
      </div>
      <Diagnostics result={data} />
    </section>
  )
}

function Source({
  source,
  chunk,
}: {
  source: SearchHit | Passage
  /** The index of the chunk to open. */
  chunk: number | undefined
}) {
  const place = formatLocation(source)
  const target = new URLSearchParams()
  if (source.page_start !== null) target.set('page', String(source.page_start))
  if (chunk !== undefined) target.set('chunk', String(chunk))
  return (
    <p className="text-sm text-muted">
      <Link
        to={`/documents/${source.document_id}?${target}`}
        className="font-medium break-words text-accent hover:underline"
      >
        {source.document_name}
        {place && `, ${place.toLowerCase()}`}
      </Link>
      {source.section_path.length > 0 && ` · ${source.section_path.join(' › ')}`}
    </p>
  )
}

function Result({ hit, place, result }: { hit: SearchHit; place: number; result: SearchResponse }) {
  const { mode, keywords } = result.diagnostics
  const reasons = [
    hit.relevance !== null && `Relevance ${hit.relevance < 0.01 ? 'below 0.01' : hit.relevance.toFixed(2)}`,
    mode !== 'keyword' && (hit.semantic ? `Meaning: place ${hit.semantic.rank}` : 'Meaning: not found'),
    mode !== 'semantic' && (hit.keyword ? `Words: place ${hit.keyword.rank}` : 'Words: not found'),
  ].filter(Boolean)
  return (
    <li className="grid grid-cols-[1.5rem_1fr] gap-3 p-4">
      <span className="text-sm font-semibold text-muted tabular-nums">{place}</span>
      <div className="min-w-0">
        <Source source={hit} chunk={hit.index} />
        <p className="mt-1.5 line-clamp-6 text-sm leading-relaxed break-words whitespace-pre-wrap">
          {highlight(hit.text, hit.keyword ? keywords : []).map((part, index) =>
            part.marked ? (
              <mark key={index} className="rounded-xs bg-amber-100 text-ink">
                {part.text}
              </mark>
            ) : (
              part.text
            ),
          )}
        </p>
        <p className="mt-2 text-xs text-muted tabular-nums">{reasons.join(' · ')}</p>
      </div>
    </li>
  )
}

function Context({ result }: { result: SearchResponse }) {
  const context = result.context
  if (!context) return null
  const indexes = new Map(result.items.map((hit) => [hit.chunk_id, hit.index]))
  const left = [
    context.duplicates > 0 && `${plural(context.duplicates, 'duplicate')} left out.`,
    context.over_budget > 0 && `${plural(context.over_budget, 'result')} did not fit.`,
  ].filter(Boolean)
  return (
    <>
      <p className="px-4 pt-4 text-sm text-muted">
        These passages would be given to a language model: {context.token_count.toLocaleString()} of
        at most 2,000 tokens. Neighbouring chunks are joined. {left.join(' ')}
      </p>
      <ol className="divide-y divide-line">
        {context.passages.map((passage) => (
          <li key={passage.number} className="grid grid-cols-[1.5rem_1fr] gap-3 p-4">
            <span className="text-sm font-semibold text-muted">{passage.number}</span>
            <div className="min-w-0">
              <Source source={passage} chunk={indexes.get(passage.chunk_ids[0]!)} />
              <p className="mt-1.5 text-sm leading-relaxed break-words whitespace-pre-wrap">
                {passage.text}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </>
  )
}

function Diagnostics({ result }: { result: SearchResponse }) {
  const { mode, keywords, semantic_candidates, keyword_candidates, timings_ms } =
    result.diagnostics
  const total = Object.values(timings_ms).reduce((sum, ms) => sum + ms, 0)
  const facts: [string, string][] = Object.entries(timings_ms).map(([stage, ms]) => [
    STAGES[stage] ?? stage,
    ms < 10 ? `${ms.toFixed(1)} ms` : formatMs(Math.round(ms)),
  ])
  if (mode !== 'keyword') facts.push(['Found by meaning', plural(semantic_candidates, 'chunk')])
  if (mode !== 'semantic') {
    facts.push(['Found by words', plural(keyword_candidates, 'chunk')])
    facts.push(['Words searched', keywords.join(', ')])
  }
  return (
    <details className="border-t border-line px-4 py-3 text-sm">
      <summary className="cursor-pointer text-muted">
        Took {formatMs(Math.round(total))}. How this search worked
      </summary>
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium break-words tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  )
}
