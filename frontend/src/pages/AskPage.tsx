import { useRef, useState } from 'react'
import { Link } from 'react-router'

import { isBusy } from '../answer'
import type { Answer, useAnswer } from '../answer'
import { api } from '../api'
import { FilterFields } from '../components/FilterFields'
import { Source, sourceLink } from '../components/Source'
import { Loading, Notice } from '../components/ui'
import { formatMs, plural } from '../format'
import { errorMessage, useLoad } from '../hooks'
import { checkForm, FILTERS, readForm, toRequest } from '../search'
import type { Citation, Passage } from '../types'

export function AskPage({ answer, ask, stop }: ReturnType<typeof useAnswer>) {
  const { data: config, error } = useLoad(api.config)
  const [form, setForm] = useState(() => ({
    ...readForm(new URLSearchParams()),
    q: answer?.question ?? '',
  }))
  const [rewrite, setRewrite] = useState(false)
  const [showFilters, setShowFilters] = useState(false)
  const problem = checkForm(form)
  const active = FILTERS.filter((name) => form[name]).length
  const busy = isBusy(answer)
  const model = config?.language_model
  const change = (next: Partial<typeof form>) => setForm({ ...form, ...next })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Ask your documents</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          The answer uses only your documents. Every source is checked against the original text.
        </p>
      </div>

      {error && <Notice kind="error">{errorMessage(error)}</Notice>}
      {model && !model.configured && (
        <Notice kind="warning">
          No key for {model.service} is set, so answers are not available yet. The readme explains
          how to add one.{' '}
          <Link to="/search" className="underline">
            Search
          </Link>{' '}
          works without a key.
        </Notice>
      )}

      <form
        className="panel"
        onSubmit={(event) => {
          event.preventDefault()
          const { query, filters } = toRequest({ ...form, q: form.q.trim() })
          void ask({ question: query, filters, rewrite })
        }}
      >
        <div className="space-y-3 p-4">
          <div className="flex flex-wrap gap-2">
            <input
              className="field min-w-60 flex-1"
              aria-label="Question"
              placeholder="Ask a question"
              maxLength={1000}
              value={form.q}
              onChange={(event) => change({ q: event.target.value })}
            />
            {busy ? (
              <button type="button" className="btn" onClick={stop}>
                Stop
              </button>
            ) : (
              <button
                className="btn btn-primary"
                disabled={!form.q.trim() || problem !== null || !model?.configured}
              >
                Ask
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
            <label
              className="flex items-center gap-2"
              title="The language model first suggests other wordings, which are searched too. This uses a second request."
            >
              <input
                type="checkbox"
                className="size-4 accent-accent"
                checked={rewrite}
                onChange={(event) => setRewrite(event.target.checked)}
              />
              Also search with other wordings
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
          {model && (
            <p className="max-w-3xl text-xs text-muted">
              Your question and the passages found for it are sent to {model.service} ({model.model}
              ). {model.privacy}
            </p>
          )}
        </div>
        {showFilters && (
          <FilterFields form={form} problem={problem} onChoose={change} onType={change} />
        )}
      </form>

      {answer && <AnswerView answer={answer} />}
    </div>
  )
}

function AnswerView({ answer }: { answer: Answer }) {
  const sources = useRef<HTMLElement>(null)
  const [selected, setSelected] = useState<Citation | null>(null)
  const { state, passages, checks } = answer
  const citations = answer.parts.flatMap((part) =>
    part.kind === 'citation' ? [part.citation] : [],
  )
  const cited = passages.filter(({ number }) => citations.some((c) => c.passage === number))
  const others = passages.filter((passage) => !cited.includes(passage))

  function select(citation: Citation) {
    setSelected(citation)
    sources.current
      ?.querySelector(`[data-passage="${citation.passage}"]`)
      ?.scrollIntoView({ block: 'nearest' })
  }

  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <section className="panel min-w-0 p-4" aria-label="Answer" aria-busy={isBusy(answer)}>
        <h2 className="font-semibold break-words">{answer.question}</h2>
        {answer.parts.length > 0 && (
          <p className="mt-3 leading-relaxed break-words whitespace-pre-wrap">
            {answer.parts.map((part, index) =>
              part.kind === 'text' ? (
                part.text
              ) : (
                <CitationMark
                  key={index}
                  citation={part.citation}
                  selected={part.citation === selected}
                  onSelect={() => select(part.citation)}
                />
              ),
            )}
          </p>
        )}
        {state === 'searching' && <Loading label="Searching your documents" />}
        {state === 'writing' && answer.parts.length === 0 && (
          <Loading label={`Reading ${plural(passages.length, 'passage')}`} />
        )}
        <div className="mt-4 space-y-3 empty:hidden">
          {state === 'not_enough_evidence' && (
            <Notice kind="warning">
              Your documents do not contain enough evidence to answer this.{' '}
              {passages.length > 0
                ? 'The closest passages are shown so that you can check.'
                : 'The search found no passages.'}
            </Notice>
          )}
          {state === 'unsupported' && (
            <Notice kind="error">
              Do not rely on this answer. None of its sources could be found in your documents.
            </Notice>
          )}
          {state === 'answered' && checks && <Checks checks={checks} />}
          {state === 'stopped' && <p className="text-sm text-muted">Stopped.</p>}
          {state === 'failed' && (
            <Notice kind="error">
              {answer.error}
              {answer.parts.length > 0 && ' The text above is not complete and was not checked.'}
            </Notice>
          )}
        </div>
        <How answer={answer} />
      </section>

      {passages.length > 0 && (
        <section ref={sources} className="panel min-w-0 overflow-hidden" aria-label="Sources">
          {cited.length > 0 && (
            <>
              <h2 className="border-b border-line px-4 py-2.5 text-sm font-semibold">Sources</h2>
              <PassageList passages={cited} citations={citations} selected={selected} />
            </>
          )}
          {others.length > 0 && (
            <details
              className="not-first:border-t not-first:border-line"
              open={state === 'not_enough_evidence' || undefined}
            >
              <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold">
                {cited.length > 0 ? 'Other passages that were read' : 'Passages that were read'} (
                {others.length})
              </summary>
              <PassageList passages={others} citations={[]} selected={null} />
            </details>
          )}
        </section>
      )}
    </div>
  )
}

function CitationMark({
  citation,
  selected,
  onSelect,
}: {
  citation: Citation
  selected: boolean
  onSelect: () => void
}) {
  const { passage, verified, quote } = citation
  const label = verified
    ? `Source ${passage}`
    : `Source ${passage}, quote not found in the document`
  return (
    <button
      type="button"
      aria-label={label}
      title={verified ? `“${quote}”` : `${label}${quote ? `: “${quote}”` : ''}`}
      onClick={onSelect}
      className={`mx-0.5 rounded px-1.5 align-baseline text-xs font-semibold tabular-nums ${
        verified ? 'bg-accent-soft text-accent' : 'bg-red-50 text-red-800'
      } ${selected ? 'ring-1 ring-current' : ''}`}
    >
      {passage}
      {!verified && '?'}
    </button>
  )
}

function Checks({ checks }: { checks: Answer['checks'] & object }) {
  const missing = checks.citations - checks.verified + checks.unknown_passages
  const open = checks.uncited_sentences
  return (
    <>
      {missing === 0 && open.length === 0 && (
        <p className="text-sm text-muted">
          {checks.verified === 1
            ? 'The quote was found in your document.'
            : `All ${checks.verified} quotes were found in your documents.`}{' '}
          Every sentence has a source.
        </p>
      )}
      {missing > 0 && (
        <Notice kind="warning">
          {plural(missing, 'source')} could not be found in your documents.
        </Notice>
      )}
      {open.length > 0 && (
        <Notice kind="warning">
          {open.length === 1 ? 'This sentence has' : 'These sentences have'} no checked source:
          <ul className="mt-1 list-disc pl-5">
            {open.map((sentence, index) => (
              <li key={index} className="break-words">
                {sentence}
              </li>
            ))}
          </ul>
        </Notice>
      )}
    </>
  )
}

function PassageList({
  passages,
  citations,
  selected,
}: {
  passages: Passage[]
  citations: Citation[]
  selected: Citation | null
}) {
  return (
    <ol className="divide-y divide-line">
      {passages.map((passage) => {
        const own = citations.filter((c) => c.passage === passage.number)
        const quotes = [...new Set(own.flatMap((c) => (c.verified ? [c.quote!] : [])))]
        // The place of the chosen quote, or of the first one, is more exact than the passage.
        const exact = own.find((c) => c === selected && c.verified) ?? own.find((c) => c.verified)
        return (
          <li
            key={passage.number}
            data-passage={passage.number}
            className={`grid grid-cols-[1.5rem_1fr] gap-3 p-4 ${
              selected?.passage === passage.number ? 'bg-accent-soft/40' : ''
            }`}
          >
            <span className="text-sm font-semibold text-muted tabular-nums">{passage.number}</span>
            <div className="min-w-0">
              <Source source={passage} chunk={passage.chunk_index} />
              <p className="mt-1.5 max-h-72 overflow-y-auto text-sm leading-relaxed break-words whitespace-pre-wrap">
                <Quoted
                  text={passage.text}
                  quotes={quotes}
                  selected={selected?.passage === passage.number ? selected.quote : null}
                />
              </p>
              {exact && (
                <p className="mt-2 text-sm">
                  <Link
                    className="font-medium text-accent hover:underline"
                    to={sourceLink(passage.document_id, exact.chunk_index, exact.page)}
                  >
                    {exact.page !== null
                      ? `Check the quote on page ${exact.page}`
                      : 'Check the quote in the document'}
                  </Link>
                </p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/** Marks the quotes. The server returns them exactly as they stand in the text. */
export function markQuotes(text: string, quotes: string[]): { text: string; quote: string | null }[] {
  const found = quotes
    .map((quote) => ({ quote, start: text.indexOf(quote) }))
    .filter(({ start }) => start >= 0)
    .sort((a, b) => a.start - b.start || b.quote.length - a.quote.length)
  const parts: { text: string; quote: string | null }[] = []
  let place = 0
  for (const { quote, start } of found) {
    const end = start + quote.length
    if (end <= place) continue // inside the one before
    const from = Math.max(start, place)
    if (from > place) parts.push({ text: text.slice(place, from), quote: null })
    parts.push({ text: text.slice(from, end), quote })
    place = end
  }
  if (place < text.length) parts.push({ text: text.slice(place), quote: null })
  return parts
}

function Quoted({
  text,
  quotes,
  selected,
}: {
  text: string
  quotes: string[]
  selected: string | null
}) {
  return markQuotes(text, quotes).map((part, index) =>
    part.quote === null ? (
      part.text
    ) : (
      <mark
        key={index}
        ref={(mark) => {
          if (mark && part.quote === selected) mark.scrollIntoView({ block: 'nearest' })
        }}
        className={`rounded-xs text-ink ${part.quote === selected ? 'bg-amber-300' : 'bg-amber-100'}`}
      >
        {part.text}
      </mark>
    ),
  )
}

const STAGES: [string, string][] = [
  ['rewrite', 'Finding other wordings'],
  ['semantic', 'Search by meaning'],
  ['keyword', 'Search by words'],
  ['variants', 'Search with other wordings'],
  ['rerank', 'Reranking'],
  ['first_words', 'Until the first words'],
  ['writing', 'Writing in total'],
]

function How({ answer }: { answer: Answer }) {
  if (!answer.model || isBusy(answer)) return null
  return (
    <details className="mt-4 border-t border-line pt-3 text-sm">
      <summary className="cursor-pointer text-muted">How this answer was made</summary>
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">
        <Fact label="Language model" value={`${answer.service}, ${answer.model}`} />
        {answer.variants.length > 0 && (
          <Fact label="Other wordings searched" value={answer.variants.join(' · ')} />
        )}
        {STAGES.filter(([stage]) => answer.timings[stage] !== undefined).map(([stage, label]) => (
          <Fact key={stage} label={label} value={formatMs(Math.round(answer.timings[stage]!))} />
        ))}
      </dl>
    </details>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className="font-medium break-words tabular-nums">{value}</dd>
    </div>
  )
}
