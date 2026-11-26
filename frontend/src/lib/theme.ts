import { useSyncExternalStore } from 'react'

export type ThemeChoice = 'light' | 'dark' | 'system'
export const THEME_KEY = 'labmate-theme' // also read by the inline script in index.html

const listeners = new Set<() => void>()
const systemDark = () => window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false

export function storedTheme(): ThemeChoice {
  try {
    const value = localStorage.getItem(THEME_KEY)
    return value === 'dark' || value === 'system' ? value : 'light'
  } catch {
    return 'light' // storage can be unavailable (private mode, blocked)
  }
}

export const resolveTheme = (choice: ThemeChoice) => (choice === 'system' ? (systemDark() ? 'dark' : 'light') : choice)

export function applyTheme(choice: ThemeChoice = storedTheme()) {
  document.documentElement.dataset.theme = resolveTheme(choice)
}

export function setTheme(choice: ThemeChoice) {
  try {
    localStorage.setItem(THEME_KEY, choice)
  } catch {
    // the choice still applies for this visit
  }
  document.documentElement.dataset.theme = resolveTheme(choice)
  listeners.forEach((notify) => notify())
}

export function useTheme() {
  const choice = useSyncExternalStore(
    (notify) => {
      listeners.add(notify)
      const media = window.matchMedia?.('(prefers-color-scheme: dark)')
      const onSystem = () => { if (storedTheme() === 'system') applyTheme('system'); notify() }
      media?.addEventListener?.('change', onSystem)
      return () => { listeners.delete(notify); media?.removeEventListener?.('change', onSystem) }
    },
    () => `${storedTheme()}:${document.documentElement.dataset.theme ?? 'light'}`,
  )
  const [selected, resolved] = choice.split(':') as [ThemeChoice, 'light' | 'dark']
  return { choice: selected, resolved, setTheme }
}
