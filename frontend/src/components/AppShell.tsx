import { useQuery } from '@tanstack/react-query'
import { FlaskConical, FolderKanban, LayoutDashboard, Menu, Settings, X } from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { Logo } from './Logo'
import { SharingConfirm } from './SharingConfirm'
import { ThemeToggle } from './ThemeToggle'
import { cx, Spinner } from './ui'

function AIStatusCard() {
  const { data, isError } = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })
  // "configured" only means a provider and key are set. Whether any AI feature may use them is separate.
  const live = Boolean(data?.live && data.live_result_text)
  const lockedOnly = Boolean(data?.live && !data.live_result_text)
  return (
    <Link to="/app/settings" data-testid="ai-status" className="block rounded-md border border-line bg-subtle p-3 text-xs leading-5 text-muted hover:border-line-strong">
      <span className="flex items-center gap-2 font-semibold text-heading">
        <span aria-hidden className={cx('size-2 shrink-0 rounded-full', live ? 'bg-ai' : 'border-2 border-warn')} />
        {isError ? 'Server unreachable' : !data ? 'Checking AI…' : live ? 'Live AI configured' : lockedOnly ? 'Live AI features are off' : 'Live AI is off'}
      </span>
      <span className="mt-0.5 block break-words">
        {isError ? 'Start the backend on port 8000.' : live ? `Requested model: ${data!.model}` : lockedOnly ? 'A provider is configured. Only the connection test can contact the provider. AI panels show the offline fallback.' : data?.configuration_problem ? 'There is a configuration problem. Open settings.' : data ? 'Offline mode: AI panels show a labelled offline fallback.' : ''}
      </span>
    </Link>
  )
}

export function AppShell() {
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const current = useMatch('/app/projects/:projectId/*')?.params.projectId ?? ''
  const projects = useQuery({ queryKey: ['projects'], queryFn: api.projects })

  useEffect(() => {
    setOpen(false)
    window.scrollTo?.(0, 0)
  }, [pathname])

  useEffect(() => {
    if (!open) return
    const close = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', close)
    return () => document.removeEventListener('keydown', close)
  }, [open])

  const link = ({ isActive }: { isActive: boolean }) =>
    cx('flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm', isActive ? 'bg-accent-soft font-medium text-accent' : 'text-muted hover:bg-subtle hover:text-text')

  return (
    <div className="app-frame min-h-screen lg:pl-64">
      <a href="#main" className="no-print sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-raised">Skip to content</a>
      <header className="no-print sticky top-0 z-30 flex items-center justify-between border-b border-line bg-surface px-4 py-2.5 lg:hidden">
        <Link to="/" aria-label="LabMate AI home"><Logo /></Link>
        <div className="flex items-center gap-1">
          <ThemeToggle />
          <button type="button" className="btn btn-ghost !p-2" aria-expanded={open} aria-controls="sidebar" onClick={() => setOpen((o) => !o)}>
            {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
            <span className="sr-only">{open ? 'Close menu' : 'Open menu'}</span>
          </button>
        </div>
      </header>

      <aside id="sidebar" aria-label="Sidebar" className={cx('no-print fixed inset-y-0 left-0 z-40 w-72 flex-col gap-5 overflow-y-auto border-r border-line bg-surface p-4 lg:flex lg:w-64', open ? 'flex animate-slide-right shadow-raised lg:animate-none lg:shadow-none' : 'hidden')}>
        <div className="flex items-center justify-between">
          <Link to="/" aria-label="LabMate AI home" className="px-1"><Logo /></Link>
          <ThemeToggle className="!hidden lg:!inline-flex" />
        </div>

        <label className="block text-xs font-semibold text-muted">
          Current project
          <select className="input mt-1 !text-sm font-normal" value={current}
            onChange={(e) => navigate(e.target.value ? `/app/projects/${e.target.value}` : '/app/projects')}>
            <option value="">{projects.data?.length ? 'Choose a project…' : 'No projects yet'}</option>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
        </label>

        <nav aria-label="Workspace" className="space-y-0.5">
          <NavLink to="/app" end className={link}><LayoutDashboard className="size-4" aria-hidden />Dashboard</NavLink>
          <NavLink to="/app/projects" end className={link}><FolderKanban className="size-4" aria-hidden />Projects</NavLink>
          <NavLink to="/app/settings" className={link}><Settings className="size-4" aria-hidden />Settings</NavLink>
        </nav>

        {Boolean(projects.data?.length) && (
          <nav aria-label="Recent projects" className="min-h-0 space-y-0.5">
            <p className="px-2.5 pb-1 text-xs font-semibold text-muted">Recently updated</p>
            {projects.data!.slice(0, 5).map((p) => (
              <NavLink key={p.id} to={`/app/projects/${p.id}`} className={link}>
                <FlaskConical className="size-4 shrink-0" aria-hidden />
                <span className="truncate">{p.title}</span>
              </NavLink>
            ))}
          </nav>
        )}
        <div className="mt-auto space-y-2">
          <AIStatusCard />
          <p className="px-1 text-xs text-muted">Local workspace. No account or sign-in.</p>
        </div>
      </aside>
      {open && <button type="button" aria-label="Close menu overlay" className="no-print fixed inset-0 z-[35] bg-overlay lg:hidden" onClick={() => setOpen(false)} />}

      <main id="main" className="mx-auto max-w-6xl px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <Suspense fallback={<Spinner />}>
          <Outlet />
        </Suspense>
      </main>
      <SharingConfirm />
    </div>
  )
}
