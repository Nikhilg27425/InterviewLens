/**
 * After an unattended interview: a few short questions about the candidate's own code,
 * one at a time, each with its own clock kept by the server.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Clock, Loader } from 'lucide-react'
import Logo from '../../components/Logo'
import { stopScreenShare } from '../../hooks/useScreenShare'
import { apiErrorMessage, candidateSession, explanationsAPI } from '../../services/api'

const PASTE_CHARS = 20

export default function CandidateExplain() {
  const sessionId = candidateSession.sessionId
  if (!sessionId) return <Navigate to="/candidate/login" replace />
  return <Questions sessionId={sessionId} />
}

function Questions({ sessionId }) {
  const navigate = useNavigate()
  const [q, setQ] = useState(null)
  const [started, setStarted] = useState(false)
  const [answer, setAnswer] = useState('')
  const [left, setLeft] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pasted = useRef(false)

  useEffect(() => { stopScreenShare() }, [])

  const show = useCallback((next) => {
    if (next.done) { navigate('/candidate/submitted', { replace: true }); return }
    pasted.current = false
    setAnswer('')
    setLeft(next.seconds_left)
    setQ(next)
  }, [navigate])

  const run = useCallback(async (request) => {
    setBusy(true)
    setError('')
    try { show((await request()).data) }
    catch (err) { setError(apiErrorMessage(err, 'Something went wrong.')) }
    finally { setBusy(false) }
  }, [show])

  const begin = () => { setStarted(true); run(() => explanationsAPI.next(sessionId)) }

  const send = useCallback(() => run(() => explanationsAPI.answer(sessionId, {
    position: q.position, answer, pasted: pasted.current,
  })), [run, sessionId, q, answer])

  // Count down from what the server said, and send whatever is there at zero
  useEffect(() => {
    if (!q) return undefined
    const end = performance.now() + q.seconds_left * 1000
    const timer = setInterval(() => setLeft(Math.max(0, Math.ceil((end - performance.now()) / 1000))), 250)
    return () => clearInterval(timer)
  }, [q])
  const sentFor = useRef(null)
  useEffect(() => {
    if (left !== 0 || !q || busy || sentFor.current === q.position) return
    sentFor.current = q.position
    send()
  }, [left, q, busy, send])

  return (
    <div className="min-h-screen bg-gray-50 flex flex-col">
      <header className="bg-white border-b border-gray-200 h-14 flex items-center px-6"><Logo size="sm" /></header>
      <main className="flex-1 flex items-start justify-center py-12 px-4">
        <div className="w-full max-w-2xl bg-white rounded-2xl border border-gray-100 shadow-sm p-8">
          {!started ? (
            <>
              <h1 className="text-2xl font-bold text-gray-900 mb-2">Your code is submitted. A few last questions</h1>
              <p className="text-gray-600 mb-6">
                You’ll get up to three short questions about the code you wrote, with 90 seconds for each. Answer in your own words;
                a sentence or two is enough. The first clock starts when you press the button.
              </p>
              <button onClick={begin} className="bg-blue-600 text-white font-semibold px-5 py-2.5 rounded-lg hover:bg-blue-700">Show the first question</button>
            </>
          ) : q ? (
            <form onSubmit={(e) => { e.preventDefault(); send() }}>
              <div className="flex items-center justify-between text-sm text-gray-500 mb-4">
                <span>Question {q.position} of {q.total}</span>
                <span className={`flex items-center gap-1.5 font-mono font-semibold ${left <= 15 ? 'text-red-600' : 'text-gray-700'}`}>
                  <Clock size={14} /> {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}
                </span>
              </div>
              {q.quote && <pre className="bg-gray-900 text-gray-100 text-xs rounded-lg p-3 mb-3 overflow-x-auto">{q.quote}</pre>}
              <label htmlFor="answer" className="block text-lg font-semibold text-gray-900 mb-3">{q.question}</label>
              <textarea
                id="answer" key={q.position} autoFocus rows={5} maxLength={5000} value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                onPaste={(e) => { if (e.clipboardData.getData('text').trim().length >= PASTE_CHARS) pasted.current = true }}
                className="w-full border border-gray-200 rounded-lg p-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <button type="submit" disabled={busy} className="mt-4 flex items-center gap-2 bg-blue-600 text-white font-semibold px-5 py-2.5 rounded-lg hover:bg-blue-700 disabled:opacity-60">
                {busy && <Loader size={14} className="animate-spin" />} {q.position === q.total ? 'Finish' : 'Next question'}
              </button>
            </form>
          ) : !error && <Loader className="animate-spin text-blue-600 mx-auto" />}
          {error && (
            <p role="alert" className="text-sm text-red-600 mt-4">
              {error} <button onClick={() => (q ? send() : begin())} className="font-semibold underline">Try again</button>
            </p>
          )}
        </div>
      </main>
    </div>
  )
}
