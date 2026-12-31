import React, { Suspense, useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import TopBar from './TopBar'
import NewSessionModal from './NewSessionModal'
import UpgradeModal from './UpgradeModal'
import Loading from './Loading'

/** Lists reload when this fires, wherever the interview was created from. */
export const INTERVIEW_CREATED = 'interviewCreated'

export default function AppLayout() {
  const [upgradeOpen, setUpgradeOpen] = useState(false)
  const [newOpen, setNewOpen] = useState(false)
  const { pathname, search } = useLocation()
  // A running interview has its own bar
  const inSession = pathname === '/live-session' && new URLSearchParams(search).has('session')

  // Listen for 402 events fired by the Axios interceptor
  useEffect(() => {
    const handler = () => setUpgradeOpen(true)
    window.addEventListener('interviewLimitReached', handler)
    window.addEventListener('openUpgradeModal', handler)
    return () => {
      window.removeEventListener('interviewLimitReached', handler)
      window.removeEventListener('openUpgradeModal', handler)
    }
  }, [])

  return (
    <div className="min-h-screen bg-ground">
      {!inSession && <TopBar onUpgradeClick={() => setUpgradeOpen(true)} onNewInterview={() => setNewOpen(true)} />}
      <Suspense fallback={<Loading />}><Outlet /></Suspense>
      {newOpen && (
        <NewSessionModal onClose={() => setNewOpen(false)} onCreated={() => window.dispatchEvent(new Event(INTERVIEW_CREATED))} />
      )}
      <UpgradeModal open={upgradeOpen} onClose={() => setUpgradeOpen(false)} />
    </div>
  )
}
