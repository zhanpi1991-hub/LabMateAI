import { lazy } from 'react'
import { Link, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import Landing from './pages/Landing'

// the workspace (and its charting library) is only downloaded when it is opened
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Projects = lazy(() => import('./pages/Projects'))
const ProjectPage = lazy(() => import('./pages/ProjectPage'))
const Settings = lazy(() => import('./pages/Settings'))

function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-4 text-center">
      <h1 className="text-2xl font-bold text-heading">Page not found</h1>
      <p className="text-muted">The address may be wrong, or the page may have moved.</p>
      <Link to="/app" className="btn btn-primary">Go to the dashboard</Link>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route element={<AppShell />}>
        <Route path="/app" element={<Dashboard />} />
        <Route path="/app/projects" element={<Projects />} />
        <Route path="/app/projects/:projectId/:tab?" element={<ProjectPage />} />
        <Route path="/app/settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}

/** One catch-all data route, so navigation blocking (unsaved edits) works with the routes above. */
export const appRoutes = [{ path: '*', element: <App /> }]
