import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { errorMessage } from '../hooks'
import { Notice } from './ui'

export function ConfirmDelete({
  title,
  children,
  remove,
  onClose,
  onDeleted,
}: {
  title: string
  children: ReactNode
  remove: () => Promise<void>
  onClose: () => void
  onDeleted: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dialog.current?.showModal()
  }, [])

  async function confirm() {
    setBusy(true)
    try {
      await remove()
      onDeleted()
    } catch (reason) {
      setError(errorMessage(reason))
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="delete-title"
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg border border-line p-5 backdrop:bg-black/40"
    >
      <h2 id="delete-title" className="font-semibold">
        {title}
      </h2>
      <p className="mt-2 text-sm break-words text-muted">{children}</p>
      {error && (
        <div className="mt-3">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancel
        </button>
        <button
          className="btn border-red-700 bg-red-700 text-white hover:bg-red-800"
          disabled={busy}
          onClick={confirm}
        >
          Delete
        </button>
      </div>
    </dialog>
  )
}
