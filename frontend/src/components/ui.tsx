import { CircleAlert, LoaderCircle, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import type { DocumentStatus } from '../types'

const STATUS: Record<DocumentStatus, { label: string; style: string }> = {
  queued: { label: 'Queued', style: 'bg-stone-100 text-stone-700' },
  processing: { label: 'Processing', style: 'bg-sky-50 text-sky-800' },
  ready: { label: 'Ready', style: 'bg-accent-soft text-accent' },
  failed: { label: 'Failed', style: 'bg-red-50 text-red-800' },
}

export function StatusBadge({ status }: { status: DocumentStatus }) {
  const { label, style } = STATUS[status]
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${style}`}
    >
      {status === 'processing' && <LoaderCircle className="size-3 animate-spin" aria-hidden />}
      {label}
    </span>
  )
}

export function Notice({
  kind,
  children,
  action,
}: {
  kind: 'error' | 'warning'
  children: ReactNode
  action?: ReactNode
}) {
  const error = kind === 'error'
  const Icon = error ? CircleAlert : TriangleAlert
  return (
    <div
      role={error ? 'alert' : 'status'}
      className={`flex items-start gap-3 rounded-lg border px-4 py-3 text-sm ${
        error
          ? 'border-red-200 bg-red-50 text-red-900'
          : 'border-amber-200 bg-amber-50 text-amber-950'
      }`}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  )
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <p className="flex items-center gap-2 p-6 text-sm text-muted" role="status">
      <LoaderCircle className="size-4 animate-spin" aria-hidden />
      {label}
    </p>
  )
}

export function Pager({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number
  limit: number
  total: number
  onChange: (offset: number) => void
}) {
  if (total <= limit) return null
  return (
    <nav className="flex items-center justify-between gap-3 p-3 text-sm" aria-label="Pages">
      <span className="text-muted tabular-nums">
        {(offset + 1).toLocaleString()}–{Math.min(offset + limit, total).toLocaleString()} of{' '}
        {total.toLocaleString()}
      </span>
      <span className="flex gap-2">
        <button className="btn" disabled={offset === 0} onClick={() => onChange(offset - limit)}>
          Previous
        </button>
        <button
          className="btn"
          disabled={offset + limit >= total}
          onClick={() => onChange(offset + limit)}
        >
          Next
        </button>
      </span>
    </nav>
  )
}
