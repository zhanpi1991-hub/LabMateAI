import { useCallback, useRef } from 'react'
import type { ProjectInput } from '../lib/types'
import { ProjectForm } from './ProjectForm'
import { Modal } from './ui'

/** The create/edit dialog. Typed changes are never discarded without asking. */
export function ProjectDialog({ title, initial, submitLabel, busy, error, onSubmit, onClose }: {
  title: string
  initial?: ProjectInput
  submitLabel: string
  busy?: boolean
  error?: unknown
  onSubmit: (value: ProjectInput) => void
  onClose: () => void
}) {
  const dirty = useRef(false)
  const setDirty = useCallback((value: boolean) => { dirty.current = value }, [])
  const close = () => {
    if (!dirty.current || window.confirm('Discard the changes you typed?')) onClose()
  }
  return (
    <Modal title={title} wide onClose={close}>
      <ProjectForm initial={initial} submitLabel={submitLabel} busy={busy} error={error} onSubmit={onSubmit} onCancel={close} onDirtyChange={setDirty} />
    </Modal>
  )
}
