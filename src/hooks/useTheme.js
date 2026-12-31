/** Light or dark, remembered in this browser. index.html applies it before the first paint. */
import { useSyncExternalStore } from 'react'

const KEY = 'interviewlens-theme'
const listeners = new Set()
const isDark = () => document.documentElement.dataset.theme === 'dark'

const apply = (dark) => {
  if (dark) document.documentElement.dataset.theme = 'dark'
  else delete document.documentElement.dataset.theme
  listeners.forEach((notify) => notify())
}

// Follow a change made in another tab
window.addEventListener('storage', (e) => { if (e.key === KEY) apply(e.newValue === 'dark') })

export function useTheme() {
  const dark = useSyncExternalStore((notify) => { listeners.add(notify); return () => listeners.delete(notify) }, isDark)
  const toggle = () => {
    apply(!dark)
    try { localStorage.setItem(KEY, dark ? 'light' : 'dark') } catch { /* storage disabled */ }
  }
  return { dark, toggle }
}
