import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import NewSessionModal from '../components/NewSessionModal'
import InviteControls from '../components/InviteControls'
import FollowUps from '../components/FollowUps'
import Loading from '../components/Loading'
import MarkedCode from '../components/MarkedCode'
import StreamVideo from '../components/StreamVideo'
import ThemeToggle from '../components/ThemeToggle'
import { Eye } from '../components/Logo'
import { LevelMeter, StreamAudio } from '../components/LiveAudio'
import { labelFor } from '../components/findingLabels'
import { useInterviewSocket } from '../hooks/useInterviewSocket'
import { useWebRTC } from '../hooks/useWebRTC'
import { editLogAPI, sessionsAPI, signalsAPI } from '../services/api'
import { blockEnd, catchUp, documentFor, formatTime, given, lineAt, linesOf, problemAt } from '../services/authorship'
import { loadSessionProblems } from '../services/problems'

const MAX_SIGNALS = 60
const CHECKS_STALE_MS = 45000   // heartbeats come every 10s
const RECORDING_MS = 10000      // how often to fetch the recording behind the margins
const REPEAT_MS = 120000        // the same signal again within this time is one note

// The recording sees pastes too, and can tell the candidate's own code from outside text
const SEEN_BY_RECORDING = new Set(['clipboard_paste', 'large_paste', 'rapid_code_gain'])

function describeDetail(detail) {
  if (!detail) return null
  let d = detail
  if (typeof d === 'string') {
    try { d = JSON.parse(d) } catch { return d }
  }
  if (typeof d !== 'object') return String(d)
  if (d.length != null) return `${d.length} characters${d.preview ? `: “${d.preview}…”` : ''}`
  if (d.reason) return String(d.reason).toLowerCase()
  return Object.entries(d).map(([k, v]) => `${k}: ${v}`).join(', ')
}

const CAMERA_FLAGS = new Set(['no_face', 'multiple_faces', 'phone_detected', 'camera_off', 'looking_away'])

const signalNote = (s) => ({
  id: s.id ?? `${s.signal_type}-${s.elapsed_seconds}-${s.timestamp}`,
  type: s.signal_type,
  t: s.elapsed_seconds != null ? s.elapsed_seconds * 1000 : null,
  title: labelFor(s.signal_type),
  detail: describeDetail(s.detail) || (CAMERA_FLAGS.has(s.signal_type) ? 'Check the video' : ''),
  risk: s.risk_level,
})

/** Repeats of one signal close together become a single note. */
function mergeRepeats(notes) {
  const out = []
  for (const n of [...notes].sort((a, b) => (a.t ?? 0) - (b.t ?? 0))) {
    const last = out.findLast((o) => o.title === n.title)
    if (last && n.type && last.type === n.type && (n.t ?? 0) - (last.t ?? 0) < REPEAT_MS) last.count++
    else out.push({ ...n, count: 1 })
  }
  return out
}

function Note({ note, onAsk, asked }) {
  const high = ['high', 'critical'].includes(note.risk)
  const facts = [note.t != null && formatTime(note.t), note.count > 1 && `${note.count} times`, note.detail].filter(Boolean).join(', ')
  return (
    <div className="signal-in">
      <p className="font-medium">{note.title}</p>
      <p className="text-muted">
        {facts}{note.risk && note.risk !== 'info' && <>{facts && ', '}{high ? <span className="text-risk font-medium">high</span> : note.risk}</>}
      </p>
      {onAsk && !asked && <button type="button" onClick={onAsk} className="link link-blue !min-h-[36px]">Ask about these lines</button>}
      {asked && <p className="text-muted">You asked about this</p>}
    </div>
  )
}

// ─── No session selected ──────────────────────────────────────────────────────

function NoSession() {
  const [showNew, setShowNew] = useState(false)
  return (
    <main className="sheet mx-4 sm:mx-6 mt-2 px-5 sm:px-[100px] py-10 min-h-[calc(100vh-4.5rem)]">
      <h1 className="h1">No interview selected</h1>
      <p className="mt-1.5 mb-6 text-base text-muted">Create a new interview, or open one from your list to watch it live.</p>
      <div className="flex gap-2">
        <button type="button" onClick={() => setShowNew(true)} className="btn btn-action">New interview</button>
        <Link to="/interviews" className="btn btn-quiet">See interviews</Link>
      </div>
      {showNew && <NewSessionModal onClose={() => setShowNew(false)} />}
    </main>
  )
}

// ─── Main component ───────────────────────────────────────────────────────────

export default function LiveSession() {
  const [searchParams] = useSearchParams()
  const sessionId = searchParams.get('session')
  if (!sessionId) return <NoSession />
  return <LiveSessionView key={sessionId} sessionId={sessionId} />
}

function LiveSessionView({ sessionId }) {
  const navigate = useNavigate()

  const [session, setSession]       = useState(null)
  const [problems, setProblems]     = useState([])
  const [loadError, setLoadError]   = useState('')
  const [now, setNow]               = useState(Date.now())
  const [messages, setMessages]     = useState([])
  const [inputMsg, setInputMsg]     = useState('')
  const [problemIdx, setProblemIdx] = useState(0)
  const [lang, setLang]             = useState('JavaScript')
  const [codes, setCodes]           = useState({})
  const [signals, setSignals] = useState([])
  const [events, setEvents] = useState([])         // notes this page adds itself: runs, similar code
  const [recording, setRecording] = useState(null)
  const [candidateOnline, setCandidateOnline] = useState(false)
  const [privateNotes, setNotes]          = useState('')
  const [notesSaved, setNotesSaved] = useState(true)
  const [busy, setBusy]             = useState(false)
  const [copied, setCopied]         = useState(false)
  const [asking, setAsking]         = useState(null)   // { problemId, language, noteId } with questions open
  const [asked, setAsked]           = useState([])     // note ids already asked about
  const [tab, setTab]               = useState('chat')
  const chatInputRef = useRef(null)
  const [checks, setChecks]         = useState(null)   // what the candidate's browser last reported

  const problem = problems[problemIdx]

  // ── Load session + problems + signal history ──
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const { data } = await sessionsAPI.get(sessionId)
        const probs = await loadSessionProblems(data)
        if (cancelled) return
        setSession(data)
        setNotes(data.notes || '')
        setProblems(probs)
        setCodes(Object.fromEntries(probs.map((p) => [p.id, { ...p.starterCode }])))
      } catch (err) {
        if (!cancelled) setLoadError(err.response?.data?.detail || 'Could not load this session.')
      }
    })()
    signalsAPI.forSession(sessionId)
      .then(({ data }) => {
        if (!cancelled) setSignals(data.slice(-MAX_SIGNALS).map(signalNote))
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [sessionId])

  // ── WebSocket + WebRTC ──
  const { connected, send, subscribe } = useInterviewSocket(sessionId)
  const { remoteStream, remoteScreen, connectionState, talkStream, setTalking } = useWebRTC({
    role: 'interviewer', send, subscribe, connected: connected && !!session && session.mode !== 'unattended',
  })
  const [micError, setMicError] = useState('')
  const toggleMic = () => {
    setMicError('')
    setTalking(!talkStream).catch(() => setMicError('Your microphone isn’t available. Check the browser’s permission.'))
  }
  const [bigScreen, setBigScreen] = useState(false)
  useEffect(() => { if (!remoteScreen) setBigScreen(false) }, [remoteScreen])

  // ── The recording: when each line was written, and what was pasted ──
  const loadRecording = useCallback(() => editLogAPI.replay(sessionId)
    .then(({ data }) => setRecording(data)).catch(() => { /* the code itself still arrives live */ }), [sessionId])
  const isActive = session?.status === 'active'
  useEffect(() => {
    loadRecording()
    if (!isActive) return undefined
    const t = setInterval(loadRecording, RECORDING_MS)
    return () => clearInterval(t)
  }, [loadRecording, isActive])

  const startedRef = useRef(null)
  startedRef.current = session?.started_at ? new Date(session.started_at).getTime() : null
  const addEvent = useCallback((note) => {
    const t = startedRef.current ? Date.now() - startedRef.current : null
    setEvents((prev) => [...prev, { id: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`, t, ...note }].slice(-MAX_SIGNALS))
  }, [])

  const problemsRef = useRef(problems)
  problemsRef.current = problems
  // Code that arrives before the problem list has loaded (e.g. the candidate's
  // catch-up burst when we connect) is held here and applied once it loads
  const pendingCode = useRef([])

  const applyCodeUpdate = useCallback((msg) => {
    const idx = problemsRef.current.findIndex((p) => String(p.id) === String(msg.problem_id))
    if (idx < 0 || msg.code == null) return
    const pid = problemsRef.current[idx].id
    setCodes((prev) => ({ ...prev, [pid]: { ...prev[pid], [msg.language]: msg.code } }))
    setProblemIdx(idx)
    if (msg.language) setLang(msg.language)
  }, [])

  // Until something arrives live, open on what the candidate was last working on
  const placed = useRef(false)
  useEffect(() => {
    if (placed.current || !problems.length || !recording) return
    placed.current = true
    const last = recording.events.findLast((e) => e.p)
    const idx = last ? problems.findIndex((p) => String(p.id) === last.p) : -1
    if (idx >= 0) { setProblemIdx(idx); setLang(last.l) }
  }, [problems, recording])

  useEffect(() => {
    if (!problems.length || !pendingCode.current.length) return
    const queued = pendingCode.current
    pendingCode.current = []
    queued.forEach(applyCodeUpdate)
  }, [problems, applyCodeUpdate])

  useEffect(() => subscribe((msg) => {
    switch (msg.type) {
      case 'code_update': {
        setCandidateOnline(true)
        if (!problemsRef.current.length) pendingCode.current.push(msg)
        else applyCodeUpdate(msg)
        return
      }
      case 'signal':
        setSignals((prev) => [...prev, signalNote(msg)].slice(-MAX_SIGNALS))
        return
      case 'code_run': {
        // The recording lists the runs; fetch it now rather than at the next poll
        loadRecording()
        return
      }
      case 'similarity_alert': {
        const detail = `${Math.round(msg.overall_score)}% similar to ${msg.source_type === 'past_submission' ? 'an earlier candidate’s code' : msg.matched_source}`
        addEvent({ title: 'Similar code found', detail, risk: 'high', problemId: msg.problem_id, language: msg.language })
        return
      }
      case 'checks':
        setChecks({ camera: msg.camera, detector: msg.detector, screen: msg.screen, at: Date.now() })
        return
      case 'finding':
        loadRecording()
        return
      case 'candidate_submitted':
        addEvent({ title: 'Submitted their final answers' })
        return
      case 'chat':
        if (msg.role === 'candidate') {
          setMessages((prev) => [...prev, {
            id: Date.now(), sender: 'candidate', text: msg.text,
            time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          }])
        }
        return
      case 'user_joined':
      case 'user_left':
        if (msg.role === 'candidate') {
          setCandidateOnline(msg.type === 'user_joined')
          // Session goes active when the candidate begins — pick up the new status/start time
          if (msg.type === 'user_joined') {
            sessionsAPI.get(sessionId).then(({ data }) => setSession(data)).catch(() => {})
          }
        }
        return
      default:
    }
  }), [subscribe, addEvent, loadRecording, sessionId, applyCodeUpdate])

  useEffect(() => {
    if (connectionState === 'connected') setCandidateOnline(true)
  }, [connectionState])

  // ── Clock ──
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  const totalSeconds = (session?.duration_minutes || 60) * 60
  const startedAt = session?.started_at ? new Date(session.started_at).getTime() : null
  const timeLeft = startedAt ? Math.max(0, Math.round(totalSeconds - (now - startedAt) / 1000)) : totalSeconds
  const isLive = session?.status === 'active'
  const uses = (check) => !session?.disabled_checks?.includes(check)
  const isOver = session?.status === 'completed' || session?.status === 'cancelled'

  const fmt = (s) => {
    const m = Math.floor(s / 60).toString().padStart(2, '0')
    const sec = (s % 60).toString().padStart(2, '0')
    return `${m}:${sec}`
  }

  const startSession = async () => {
    setBusy(true)
    try {
      const { data } = await sessionsAPI.start(sessionId)
      setSession(data)
    } finally {
      setBusy(false)
    }
  }

  const endSession = async () => {
    if (!window.confirm('End this interview for the candidate? This cannot be undone.')) return
    setBusy(true)
    try {
      await saveNotes()
      await sessionsAPI.end(sessionId)
      send({ type: 'end_session' })
      navigate(`/interviews/${sessionId}`)
    } catch {
      setBusy(false)
    }
  }

  const saveNotes = async () => {
    if (notesSaved) return
    await sessionsAPI.update(sessionId, { notes: privateNotes })
    setNotesSaved(true)
  }

  const copyToken = () => {
    navigator.clipboard.writeText(session.access_token).catch(() => {})
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const sendText = (text) => {
    const delivered = send({ type: 'chat', text })
    setMessages((prev) => [...prev, {
      id: Date.now(), sender: 'interviewer', text, failed: !delivered,
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    }])
  }
  const sendMessage = (e) => {
    e?.preventDefault()
    const text = inputMsg.trim()
    if (!text) return
    sendText(text)
    setInputMsg('')
  }

  // ── The page: this problem's code, with everything that happened beside it ──
  const code = problem ? codes[problem.id]?.[lang] ?? '' : ''
  const lines = useMemo(() => {
    if (!problem) return []
    const recorded = documentFor(recording?.events ?? [], String(problem.id), lang)
    const t = startedRef.current ? Date.now() - startedRef.current : 0
    // Before anything arrives live (a reload, or after the interview) the recording is all there is
    const untouched = code === (problem.starterCode[lang] ?? '')
    if (!recorded) return linesOf(given(code))
    return linesOf(untouched ? recorded : catchUp(recorded, code, t))
  }, [recording, problem, lang, code])

  const notes = useMemo(() => {
    if (!problem) return []
    const log = recording?.events ?? []
    const here = String(problem.id)
    const all = [
      ...signals.filter((s) => !(recording?.recorded && SEEN_BY_RECORDING.has(s.type))),
      ...events,
      ...(recording?.findings ?? []).map((f) => ({
        id: `finding-${f.type}-${f.t}`, t: f.t, title: labelFor(f.type), detail: f.detail?.replace(/^Pasted (\d+ characters) from outside the interview$/, '$1'), risk: f.risk_level, problemId: f.problem_id, language: f.language, ask: !!f.problem_id,
      })),
      ...(recording?.runs ?? []).map((r) => ({
        id: `run-${r.t}`, t: r.t, title: r.is_final ? 'Submitted this' : 'Ran the tests', detail: r.total ? `${r.passed} of ${r.total} passed` : 'not graded', problemId: r.problem_id,
      })),
    ].filter((n) => (n.problemId ? String(n.problemId) === here : !log.length || n.t == null || String(problemAt(log, n.t)) === here))
    return mergeRepeats(all).map((n) => ({ ...n, line: lineAt(lines, n.t) }))
  }, [signals, events, recording, problem, lines])

  if (loadError) {
    return (
      <main className="sheet m-4 sm:m-6 px-5 sm:px-[100px] py-10 min-h-[calc(100vh-3rem)]">
        <h1 className="h1">This interview couldn’t be opened</h1>
        <p role="alert" className="mt-1.5 text-base text-risk">{loadError}</p>
        <Link to="/interviews" className="link">Back to interviews</Link>
      </main>
    )
  }

  if (!session || !problem) return <Loading />

  const name = (session.candidate_name || 'the candidate').split(' ')[0]
  const Name = session.candidate_name ? name : 'The candidate'
  const unattended = session.mode === 'unattended'
  const stale = !checks || now - checks.at > CHECKS_STALE_MS
  const problemsWithChecks = !isLive ? [] : stale
    ? [checks ? 'Nothing is being recorded' : null]
    : [
        uses('camera') && !checks.camera && 'Camera is off',
        uses('camera') && checks.detector !== 'ok' && (checks.detector === 'loading' ? 'Face and phone check is loading' : 'Face and phone check isn’t working'),
        uses('screen') && (!unattended || session.consented_at) && !checks.screen && 'Screen isn’t shared',
      ]
  const failing = problemsWithChecks.filter(Boolean)
  const languages = Object.keys(codes[problem.id] ?? {}).filter((l) => l === lang || codes[problem.id][l] !== (problem.starterCode[l] ?? ''))
  const ask = (note) => setAsking({ noteId: note?.id, line: note ? blockEnd(lines, note.line) : lines.length - 1, problemId: note?.problemId ?? problem.id, language: note?.language ?? lang })
  const sendQuestion = (text) => {
    sendText(text)
    if (asking.noteId) setAsked((prev) => [...prev, asking.noteId])
    setAsking(null)
    setTab('chat')
    chatInputRef.current?.focus()
  }

  return (
    <div className="flex flex-col min-h-screen lg:h-screen">
      <header className="ground flex flex-wrap items-center justify-between gap-x-6 min-h-[64px] px-4 sm:px-6 flex-shrink-0">
        <div className="flex items-center gap-3.5 min-w-0">
          <Link to="/dashboard" aria-label="Back to the dashboard" className="py-3"><Eye /></Link>
          <h1 className="text-[19px] font-bold truncate">{session.candidate_name || 'Candidate'}</h1>
          <p className="text-base text-muted truncate">{session.title}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <p role="timer" className="text-[19px] font-bold mr-3">
            {isOver ? 'Ended' : <>{startedAt ? fmt(timeLeft) : `${session.duration_minutes}:00`} <span className="text-base font-normal text-muted">{startedAt ? 'left' : 'not started'}</span></>}
          </p>
          <ThemeToggle />
          {!isOver && <button type="button" onClick={endSession} disabled={busy} className="btn btn-quiet">End session</button>}
          {!isLive && !isOver
            ? <button type="button" onClick={startSession} disabled={busy} className="btn btn-action">Start session</button>
            : <Link to={`/interviews/${sessionId}`} className="btn btn-action">Complete evaluation</Link>}
        </div>
      </header>

      <div className="flex-1 min-h-0 grid lg:grid-cols-[minmax(0,1fr)_minmax(300px,364px)] gap-6 px-4 sm:px-6 pt-2">
        <main tabIndex={0} aria-label="Candidate’s code, read only" className="sheet min-h-[60vh] lg:min-h-0 overflow-y-auto scrollbar-thin px-5 sm:pl-[22px] sm:pr-6 pt-[34px] pb-10">
          <div className="md:pl-[78px] flex flex-wrap justify-between gap-x-8 gap-y-2 mb-10">
            <div className="max-w-[600px]">
              <h2 className="h1">{problem.title}</h2>
              <p className="mt-1.5 text-base text-muted">
                {!startedAt ? `${session.duration_minutes} minutes, not started yet.` : unattended && !isOver ? `${Name} is taking this alone. There is no live video or sound; you’ll get an email when it’s ready to review.` : lang}
              </p>
            </div>
            <div className="flex flex-wrap items-start -mt-1 -mr-1">
              {problems.length > 1 && problems.map((p, i) => (
                <button key={p.id} type="button" className="seg mr-5" aria-pressed={i === problemIdx} onClick={() => { setProblemIdx(i); setAsking(null) }}>{p.title}</button>
              ))}
              {languages.length > 1 && (
                <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} className="field !w-auto mr-2">
                  {languages.map((l) => <option key={l}>{l}</option>)}
                </select>
              )}
              {!isOver && !asking && <button type="button" className="btn btn-quiet" onClick={() => ask(null)}>Suggest questions</button>}
            </div>
          </div>

          <MarkedCode
            lines={lines}
            language={lang}
            notes={notes.map((n) => ({ id: n.id, line: n.line, node: <Note note={n} asked={asked.includes(n.id)} onAsk={(n.ask || n.risk === 'high' && n.problemId) && !isOver && asking?.noteId !== n.id ? () => ask(n) : null} /> }))}
            inserts={asking && String(asking.problemId) === String(problem.id) ? [{
              id: 'ask', line: asking.line,
              node: <FollowUps sessionId={sessionId} problemId={asking.problemId} language={asking.language} name={name} onSend={sendQuestion} onClose={() => setAsking(null)} />,
            }] : []}
          />
        </main>

        <aside aria-label={Name} className="ground flex flex-col min-h-0 lg:overflow-y-auto scrollbar-thin pb-5">
          {remoteStream ? (
            <>
              <StreamVideo stream={remoteStream} className="w-full aspect-video object-cover bg-slot flex-shrink-0" />
              <StreamAudio stream={remoteStream} />
            </>
          ) : (
            <div className="w-full aspect-video flex-shrink-0 bg-slot flex items-center justify-center text-base text-center px-4">
              {isOver ? 'The interview has ended' : unattended ? 'No live video' : candidateOnline ? 'Connecting video' : `${Name} isn’t here yet`}
            </div>
          )}

          {!isOver && (
            <div className="flex flex-wrap justify-between items-center gap-x-4 my-1 text-sm">
              {remoteStream ? (
                <button type="button" onClick={toggleMic} aria-pressed={!!talkStream} className="inline-flex items-center gap-2 min-h-[44px] font-medium hover:underline">
                  <span className={`w-[9px] h-[9px] rounded-full border-2 border-ink ${talkStream ? 'bg-ink' : ''}`} />
                  {talkStream ? `${Name} can hear you` : `Talk to ${name}`}
                </button>
              ) : <span className="min-h-[44px] inline-flex items-center text-muted">{connected ? 'Connected' : 'You are offline, reconnecting'}</span>}
              {remoteStream && (remoteStream.getAudioTracks().length
                ? <LevelMeter stream={remoteStream} label={`${Name}’s sound level`} />
                : <span className="text-risk">No microphone</span>)}
            </div>
          )}
          {micError && <p role="alert" className="text-sm text-risk mb-2">{micError}</p>}
          {isLive && (failing.length || !checks
            ? <p className={`text-sm mb-2 ${failing.length ? 'text-risk' : 'text-muted'}`}>{failing.length ? `${failing.join('. ')}.` : 'Waiting for the first check.'}</p>
            : <p className="text-sm text-muted mb-2">All checks working</p>)}

          {!isOver && (remoteScreen ? (
            <button type="button" onClick={() => setBigScreen(true)} aria-label="Enlarge the shared screen" className="block w-full flex-shrink-0 cursor-zoom-in">
              <StreamVideo stream={remoteScreen} className="w-full aspect-video object-contain bg-slot" />
            </button>
          ) : !unattended && isLive && <p className="text-sm text-muted">No shared screen</p>)}

          {['scheduled', 'waiting'].includes(session.status) && (
            <div className="mt-2 text-sm">
              <button type="button" onClick={copyToken} className="link !text-ink">{copied ? 'Copied' : 'Copy access code'}: <span className="font-mono ml-1.5">{session.access_token}</span></button>
              {session.candidate_email && <InviteControls session={session} onSessionChange={setSession} compact />}
            </div>
          )}

          <div className="flex gap-5 mt-2.5">
            <button type="button" className="seg" aria-pressed={tab === 'chat'} onClick={() => setTab('chat')}>Chat</button>
            <button type="button" className="seg" aria-pressed={tab === 'notes'} onClick={() => setTab('notes')}>Your notes</button>
          </div>
          {tab === 'chat' ? (
            <div className="flex-1 min-h-[200px] flex flex-col">
              <div className="flex-1 min-h-0 overflow-y-auto scrollbar-thin space-y-2.5 text-sm" aria-live="polite">
                {!messages.length && <p className="text-muted">What you send appears on {name === 'the candidate' ? 'their' : `${name}’s`} screen.</p>}
                {messages.map((m) => (
                  <p key={m.id} className="break-words">
                    <span className="font-semibold">{m.sender === 'interviewer' ? 'You' : Name}</span> {m.text}
                    {m.failed && <span className="text-risk"> Not delivered, you are offline.</span>}
                  </p>
                ))}
              </div>
              <form onSubmit={sendMessage} className="flex gap-1.5 pt-3">
                <input ref={chatInputRef} value={inputMsg} onChange={(e) => setInputMsg(e.target.value)} aria-label={`Message ${name}`} placeholder={`Message ${name}`} className="field flex-1 min-w-0" />
                <button type="submit" className="btn btn-quiet">Send</button>
              </form>
            </div>
          ) : (
            <label className="flex-1 min-h-[200px] flex flex-col text-sm text-muted">
              <textarea value={privateNotes} onChange={(e) => { setNotes(e.target.value); setNotesSaved(false) }} onBlur={() => saveNotes().catch(() => {})}
                aria-label="Your notes" placeholder="Only you can see these." className="field flex-1 py-3 resize-none" />
              <span className="pt-1.5">{notesSaved ? 'Saved' : 'Saves when you leave the box'}</span>
            </label>
          )}
        </aside>
      </div>

      {bigScreen && remoteScreen && (
        <div role="dialog" aria-modal="true" aria-label="Shared screen" className="fixed inset-0 z-50 bg-black/80 flex flex-col p-4 sm:p-8" onClick={() => setBigScreen(false)}>
          <button type="button" autoFocus onKeyDown={(e) => e.key === 'Escape' && setBigScreen(false)} className="btn btn-action self-end mb-3">Close</button>
          <StreamVideo stream={remoteScreen} className="flex-1 min-h-0 w-full object-contain" />
        </div>
      )}
    </div>
  )
}
