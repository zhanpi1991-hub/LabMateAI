import { AlertTriangle, ChevronRight, CircleAlert, Loader2, RotateCw, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type ReactNode,
} from 'react'

export const cx = (...classes: (string | false | null | undefined)[]) => classes.filter(Boolean).join(' ')

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  small?: boolean
  busy?: boolean
}

export function Button({ variant = 'secondary', small, busy, className, children, disabled, ...props }: ButtonProps) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cx('btn', `btn-${variant}`, small && 'btn-sm', className)}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export function Field({ label, hint, required, children }: {
  label: string; hint?: string; required?: boolean; children: (id: string) => ReactNode
}) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
        {required && <span className="text-danger" aria-hidden> *</span>}
      </label>
      {children(id)}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  )
}

/** Wide content that scrolls sideways must be focusable so keyboard users can scroll it. */
export function ScrollRegion({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div role="region" aria-label={label} tabIndex={0} className={cx('overflow-x-auto', className)}>
      {children}
    </div>
  )
}

export interface Crumb {
  label: string
  to?: string
}

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="no-print">
      <ol className="flex min-w-0 items-center gap-1 text-sm text-muted">
        {items.map((item, index) => (
          <li key={`${item.label}-${index}`} className={cx('flex items-center gap-1', index === 0 || (index === items.length - 1 && items.length > 2) ? 'shrink-0' : 'min-w-0')}>
            {index > 0 && <ChevronRight className="size-3.5 shrink-0" aria-hidden />}
            {item.to ? (
              <Link to={item.to} className="block max-w-[18rem] truncate rounded py-1 hover:text-accent hover:underline">{item.label}</Link>
            ) : (
              <span aria-current="page" className="block max-w-[16rem] truncate py-1 text-text">{item.label}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  )
}

export function PageHeader({ title, description, actions, crumbs, badges }: {
  title: string; description?: ReactNode; actions?: ReactNode; crumbs?: Crumb[]; badges?: ReactNode
}) {
  return (
    <header className="no-print space-y-2">
      {crumbs && <Breadcrumbs items={crumbs} />}
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="page-title break-words">{title}</h1>
          {badges && <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted">{badges}</div>}
          {description && <p className="mt-1 max-w-2xl text-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 py-12 text-sm text-muted">
      <Loader2 className="size-5 animate-spin text-accent" aria-hidden />
      {label}…
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[10px] border border-danger/30 bg-danger-soft p-4 text-sm text-danger">
      <CircleAlert className="size-5 shrink-0" aria-hidden />
      <p className="flex-1">{error instanceof Error ? error.message : 'Something went wrong.'}</p>
      {onRetry && (
        <Button small onClick={onRetry}><RotateCw className="size-3.5" aria-hidden />Try again</Button>
      )}
    </div>
  )
}

export function EmptyState({ icon, title, children, action }: {
  icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center rounded-[10px] border border-dashed border-line bg-surface px-6 py-10 text-center">
      {icon && <div className="mb-3 text-accent" aria-hidden>{icon}</div>}
      <h3 className="text-base font-semibold">{title}</h3>
      {children && <p className="mt-1 max-w-md text-sm text-muted">{children}</p>}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  )
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'info'; children: ReactNode }) {
  return (
    <div className={cx('flex gap-2.5 rounded-md border px-3 py-2.5 text-sm',
      tone === 'warn' ? 'border-warn/25 bg-warn-soft text-warn' : 'border-accent/25 bg-accent-soft text-accent')}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div>{children}</div>
    </div>
  )
}

export const SampleBadge = () => (
  <span className="inline-flex items-center rounded border border-warn/30 bg-warn-soft px-1.5 py-0.5 text-xs font-medium text-warn">
    Simulated sample data
  </span>
)

export function Modal({ title, onClose, children, wide }: {
  title: string; onClose: () => void; children: ReactNode; wide?: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  const titleId = useId()
  const close = useRef(onClose)
  close.current = onClose

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const dialog = ref.current!
    const focusable = () =>
      [...dialog.querySelectorAll<HTMLElement>('input, textarea, select, button, a[href]')].filter((e) => !e.hasAttribute('disabled'))
    ;(focusable()[1] ?? dialog).focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close.current()
      if (event.key !== 'Tab') return
      const items = focusable()
      const edge = event.shiftKey ? items[0] : items[items.length - 1]
      if (document.activeElement === edge) {
        event.preventDefault()
        items[event.shiftKey ? items.length - 1 : 0]?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      previous?.focus()
    }
  }, [])

  return (
    <div className="fixed inset-0 z-50 flex animate-fade items-end justify-center bg-overlay sm:items-center sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}
        className={cx('max-h-[92vh] w-full overflow-y-auto rounded-t-xl bg-surface animate-rise shadow-raised sm:rounded-panel', wide ? 'sm:max-w-2xl' : 'sm:max-w-md')}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 id={titleId} className="text-lg font-semibold">{title}</h2>
          <button type="button" className="btn btn-ghost !p-1.5" onClick={onClose} aria-label="Close dialog">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export function ConfirmDialog({ title, message, confirmLabel, busy, onConfirm, onCancel }: {
  title: string; message: string; confirmLabel: string; busy?: boolean; onConfirm: () => void; onCancel: () => void
}) {
  return (
    <Modal title={title} onClose={onCancel}>
      <p className="text-sm text-muted">{message}</p>
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant="danger" busy={busy} onClick={onConfirm}>{confirmLabel}</Button>
      </div>
    </Modal>
  )
}

type Toast = { id: number; message: string; tone: 'ok' | 'error' }
const ToastContext = createContext<(message: string, tone?: Toast['tone']) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(0)
  const push = useCallback((message: string, tone: Toast['tone'] = 'ok') => {
    const id = ++next.current
    setToasts((all) => [...all.slice(-2), { id, message, tone }])
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), tone === 'error' ? 7000 : 3500)
  }, [])
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="no-print pointer-events-none fixed inset-x-3 bottom-3 z-[60] flex flex-col items-center gap-2 sm:left-auto sm:items-end">
        {toasts.map((t) => (
          <div key={t.id} className={cx('pointer-events-auto max-w-sm animate-rise rounded-md px-4 py-2.5 text-sm text-white shadow-raised', t.tone === 'ok' ? 'bg-primary' : 'bg-toast-error')}>
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
