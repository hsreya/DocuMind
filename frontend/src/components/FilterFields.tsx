import type { ReactNode } from 'react'

import { allDocuments, api } from '../api'
import { useLoad } from '../hooks'
import { FILTERS } from '../search'
import type { SearchForm } from '../search'

/** Choices are reported with `onChoose` and typed text with `onType`, so pages can react later. */
export function FilterFields({
  form,
  problem,
  onChoose,
  onType,
}: {
  form: SearchForm
  problem: string | null
  onChoose: (change: Partial<SearchForm>) => void
  onType: (change: Partial<SearchForm>) => void
}) {
  const documents = useLoad(allDocuments)
  const collections = useLoad(api.collections)
  const active = FILTERS.filter((name) => form[name]).length
  return (
    <div className="grid gap-3 border-t border-line p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
      <Choice
        label="Collection"
        all="All collections"
        value={form.collection}
        options={(collections.data ?? []).map(({ id, name }) => [id, name])}
        onChange={(collection) => onChoose({ collection })}
      />
      <Choice
        label="Document"
        all="All documents"
        value={form.document}
        options={(documents.data ?? []).map(({ id, filename }) => [id, filename])}
        onChange={(document) => onChoose({ document })}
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
        onChange={(value) => onChoose({ type: value })}
      />
      <Labelled label="Section name contains">
        <input
          className="field w-full"
          maxLength={200}
          value={form.section}
          onChange={(event) => onType({ section: event.target.value })}
        />
      </Labelled>
      <Labelled label="Added from">
        <input
          type="date"
          className="field w-full"
          value={form.from}
          onChange={(event) => onType({ from: event.target.value })}
        />
      </Labelled>
      <Labelled label="Added until">
        <input
          type="date"
          className="field w-full"
          value={form.to}
          onChange={(event) => onType({ to: event.target.value })}
        />
      </Labelled>
      <Labelled label="From page (PDF)">
        <input
          inputMode="numeric"
          className="field w-full"
          value={form.page_from}
          onChange={(event) => onType({ page_from: event.target.value.trim() })}
        />
      </Labelled>
      <Labelled label="To page (PDF)">
        <input
          inputMode="numeric"
          className="field w-full"
          value={form.page_to}
          onChange={(event) => onType({ page_to: event.target.value.trim() })}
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
            onChoose(Object.fromEntries(FILTERS.map((name) => [name, ''])))
          }
        >
          Clear filters
        </button>
      )}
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
