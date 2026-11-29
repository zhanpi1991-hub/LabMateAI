/** The privacy preview: shows the exact outgoing text and sends nothing until it is confirmed. */
import { useEffect, useState } from 'react'
import { setSharingConfirmer, type SharingPreview } from '../lib/api'
import { Button, Modal, Notice } from './ui'

type Pending = { preview: SharingPreview; resolve: (approved: boolean) => void }

const BLOCK = 'max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-subtle p-2 text-xs'

export function SharingConfirm() {
  const [pending, setPending] = useState<Pending | null>(null)

  useEffect(() => {
    let current: Pending | null = null
    setSharingConfirmer((preview) => new Promise<boolean>((resolve) => {
      current?.resolve(false) // only one preview can be open; an older one is declined
      current = { preview, resolve }
      setPending(current)
    }))
    return () => {
      current?.resolve(false)
      setSharingConfirmer(null)
    }
  }, [])

  if (!pending) return null
  const { preview, resolve } = pending
  const decide = (approved: boolean) => {
    resolve(approved)
    setPending(null)
  }

  return (
    <Modal title="Confirm what will be shared" onClose={() => decide(false)} wide>
      <div className="space-y-3 text-sm">
        <p>
          Nothing has been sent. The text below would go to <strong>{preview.destination}</strong>, requesting{' '}
          <strong>{preview.requested_model}</strong>. The request may cost money.
        </p>
        <Notice>
          Read it for names or other personal details. Uploaded filenames and email addresses are removed
          automatically. Names and other details typed into project text are <strong>not</strong> detected.
        </Notice>
        <div>
          <h3 className="mb-1 font-semibold">Your content</h3>
          <pre tabIndex={0} aria-label="Content to be sent" className={BLOCK}>
            {preview.messages.map((m) => `${m.role}:\n${m.content}`).join('\n\n')}
          </pre>
        </div>
        <details className="rounded-md border border-line">
          <summary className="px-3 py-2 font-medium">Instructions sent with it</summary>
          <pre tabIndex={0} aria-label="Instructions to be sent" className={`${BLOCK} m-2`}>{preview.instructions}</pre>
        </details>
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={() => decide(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => decide(true)}>Send to provider</Button>
        </div>
      </div>
    </Modal>
  )
}
