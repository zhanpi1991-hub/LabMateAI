import { useEffect } from 'react'
import { useBlocker } from 'react-router-dom'

export const UNSAVED_MESSAGE = 'You have unsaved changes. Leave and discard them?'

/**
 * Asks before unsaved text is thrown away: in-app links, the browser Back and Forward buttons,
 * switching dataset (a query-string change), reloading and closing the tab.
 * Only one guarded editor can be mounted at a time (a router supports one blocker).
 */
export function useUnsavedGuard(dirty: boolean) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && (currentLocation.pathname !== nextLocation.pathname || currentLocation.search !== nextLocation.search),
  )

  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm(UNSAVED_MESSAGE)) blocker.proceed()
    else blocker.reset()
  }, [blocker])

  useEffect(() => {
    if (!dirty) return
    const beforeUnload = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', beforeUnload)
    return () => window.removeEventListener('beforeunload', beforeUnload)
  }, [dirty])
}
