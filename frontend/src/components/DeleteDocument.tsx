import { api } from '../api'
import { ConfirmDelete } from './ConfirmDelete'

export function DeleteDocument({
  document,
  onClose,
  onDeleted,
}: {
  document: { id: string; filename: string }
  onClose: () => void
  onDeleted: () => void
}) {
  return (
    <ConfirmDelete
      title="Delete this document?"
      remove={() => api.remove(document.id)}
      onClose={onClose}
      onDeleted={onDeleted}
    >
      “{document.filename}” and its extracted text will be removed. This cannot be undone.
    </ConfirmDelete>
  )
}
