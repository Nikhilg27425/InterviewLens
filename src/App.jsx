import React, { Suspense, lazy } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'

import { AuthProvider } from './contexts/AuthContext'
import { SubscriptionProvider } from './contexts/SubscriptionContext'
import ProtectedRoute from './components/ProtectedRoute'
import AppLayout from './components/AppLayout'
import Loading from './components/Loading'

// ── Interviewer pages ──────────────────────────────────────────────────────
const LandingPage = lazy(() => import('./pages/LandingPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const OAuthCallback = lazy(() => import('./pages/OAuthCallback'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Interviews = lazy(() => import('./pages/Interviews'))
const InterviewDetails = lazy(() => import('./pages/InterviewDetails'))
const LiveSession = lazy(() => import('./pages/LiveSession'))
const CodeAnalysis = lazy(() => import('./pages/CodeAnalysis'))
const Insights = lazy(() => import('./pages/Insights'))
const Problems = lazy(() => import('./pages/Problems'))
const ProblemEditor = lazy(() => import('./pages/ProblemEditor'))
const Settings = lazy(() => import('./pages/Settings'))
const Help = lazy(() => import('./pages/Help'))
const Billing = lazy(() => import('./pages/Billing'))

// ── Candidate pages ────────────────────────────────────────────────────────
const CandidateLogin = lazy(() => import('./pages/candidate/CandidateLogin'))
const CandidateWaitingRoom = lazy(() => import('./pages/candidate/CandidateWaitingRoom'))
const CandidateInterviewPage = lazy(() => import('./pages/candidate/CandidateInterviewPage'))
const CandidateSubmitted = lazy(() => import('./pages/candidate/CandidateSubmitted'))
const CandidateExplain = lazy(() => import('./pages/candidate/CandidateExplain'))

export default function App() {
  return (
    <AuthProvider>
      <SubscriptionProvider>
        <Suspense fallback={<Loading />}>
        <Routes>
          {/* ── Public / marketing ── */}
          <Route path="/" element={<LandingPage />} />

          {/* ── Interviewer auth ── */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/auth/callback" element={<OAuthCallback />} />

          {/* ── Candidate flow (standalone — no sidebar/navbar) ── */}
          <Route path="/candidate/login" element={<CandidateLogin />} />
          <Route path="/candidate/waiting-room" element={<CandidateWaitingRoom />} />
          <Route path="/candidate/interview" element={<CandidateInterviewPage />} />
          <Route path="/candidate/explain" element={<CandidateExplain />} />
          <Route path="/candidate/submitted" element={<CandidateSubmitted />} />

          {/* ── Interviewer app (with sidebar + navbar) - PROTECTED ── */}
          <Route element={
            <ProtectedRoute>
              <AppLayout />
            </ProtectedRoute>
          }>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/live-session" element={<LiveSession />} />
            <Route path="/interviews" element={<Interviews />} />
            <Route path="/interviews/:id" element={<InterviewDetails />} />
            <Route path="/code-analysis" element={<CodeAnalysis />} />
            <Route path="/insights" element={<Insights />} />
            <Route path="/problems" element={<Problems />} />
            <Route path="/problems/new" element={<ProblemEditor />} />
            <Route path="/problems/:id" element={<ProblemEditor />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/help" element={<Help />} />
            <Route path="/billing" element={<Billing />} />
          </Route>

          {/* ── Fallback ── */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </SubscriptionProvider>
    </AuthProvider>
  )
}
