import React, { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import Logo from './Logo'
import ThemeToggle from './ThemeToggle'
import { useAuth } from '../contexts/AuthContext'
import { useSubscription } from '../contexts/SubscriptionContext'

const PAGES = [
  ['Dashboard', '/dashboard'], ['Interviews', '/interviews'], ['Problem Bank', '/problems'],
  ['Code Analysis', '/code-analysis'], ['Insights', '/insights'],
]
const ACCOUNT = [['Billing', '/billing'], ['Settings', '/settings'], ['Help Center', '/help']]

const item = 'flex items-center w-full min-h-[44px] px-3.5 rounded-md text-base text-ink text-left hover:bg-hover'

/** A button that opens a small panel. Closes on Escape, an outside click, or when focus leaves. */
function Menu({ label, className = '', children }) {
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  const button = useRef(null)
  const { pathname } = useLocation()

  useEffect(() => setOpen(false), [pathname])
  useEffect(() => {
    if (!open) return undefined
    const outside = (e) => { if (!box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])

  return (
    <div ref={box} className={`relative ${className}`}
      onKeyDown={(e) => { if (e.key === 'Escape' && open) { setOpen(false); button.current?.focus() } }}
      onBlur={(e) => { if (e.relatedTarget && !box.current?.contains(e.relatedTarget)) setOpen(false) }}>
      <button ref={button} type="button" className="btn btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}>{label}</button>
      {open && (
        <div className="absolute right-0 top-[50px] z-50 w-60 p-1.5 rounded-lg bg-field shadow-[0_0_0_1px_rgba(0,0,0,0.12),0_12px_28px_rgba(0,0,0,0.18)]">
          {children}
        </div>
      )}
    </div>
  )
}

export default function TopBar({ onUpgradeClick, onNewInterview }) {
  const navigate = useNavigate()
  const { logout, user } = useAuth()
  const { used, limit, isUnlimited, isExpired, loading } = useSubscription()

  const signOut = () => { logout(); navigate('/login', { replace: true }) }

  return (
    <header className="ground sticky top-0 z-40 bg-ground flex items-center justify-between gap-4 h-16 px-4 sm:px-6">
      <div className="flex items-center gap-10 min-w-0">
        <Link to="/dashboard" aria-label="InterviewLens, dashboard"><Logo /></Link>
        <nav aria-label="App" className="hidden lg:flex gap-6">
          {PAGES.map(([label, to]) => <NavLink key={to} to={to} className="seg hover:text-ink">{label}</NavLink>)}
        </nav>
      </div>
      <div className="flex items-center gap-1.5 flex-shrink-0">
        <ThemeToggle className="hidden sm:inline-flex" />
        <Menu label={<><span className="hidden lg:inline">Account</span><span className="lg:hidden">Menu</span></>}>
          <nav aria-label="App" className="lg:hidden">
            {PAGES.map(([label, to]) => <NavLink key={to} to={to} className={item}>{label}</NavLink>)}
          </nav>
          <p className="px-3.5 pt-2 pb-1 text-xs text-muted truncate">{user?.full_name || user?.email}</p>
          {ACCOUNT.map(([label, to]) => <Link key={to} to={to} className={item}>{label}</Link>)}
          {!loading && !isUnlimited && (
            <button type="button" className={`${item} justify-between`} onClick={onUpgradeClick}>
              {isExpired ? 'Renew plan' : 'Upgrade'}
              <span className="text-xs text-muted">{isExpired ? 'Expired' : `${used} of ${limit} used`}</span>
            </button>
          )}
          <button type="button" className={item} onClick={signOut}>Sign out</button>
        </Menu>
        <button type="button" className="btn btn-action" onClick={onNewInterview}>New interview</button>
      </div>
    </header>
  )
}
