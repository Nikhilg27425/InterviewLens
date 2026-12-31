import React from 'react'
import { useTheme } from '../hooks/useTheme'

export default function ThemeToggle({ className = '' }) {
  const { dark, toggle } = useTheme()
  return (
    <button type="button" onClick={toggle} aria-pressed={dark} className={`btn btn-quiet ${className}`}>
      {dark ? 'Light mode' : 'Dark mode'}
    </button>
  )
}
