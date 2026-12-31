/**
 * CodeReplay — plays back how the candidate wrote their code, with outside pastes,
 * time away and code runs marked on the timeline.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle, Loader, Pause, Play, ShieldAlert, Video } from 'lucide-react'
import { editLogAPI } from '../services/api'
import { applyEdit } from '../hooks/editDiff'

const SPEEDS = [1, 4, 16]
const TICK_MS = 100
const IDLE_SKIP_MS = 3000   // pauses longer than this are cut short during playback

const fmt = (ms) => {
  const s = Math.floor(ms / 1000)
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

export const FINDING_LABELS = {
  external_paste:        'Pasted from outside',
  bulk_insert:           'Code appeared at once',
  rapid_typing:          'Unusually fast typing',
  linear_typing:         'Typed without corrections',
  absence_then_solution: 'Away, then a solution',
  submission_mismatch:   'Submission doesn’t match recording',
  unexpected_text:       'Unrecorded code',
  monitoring_gap:        'Gap in the recording',
}

/** Index of the last event at or before `t`, or -1. */
function lastIndexAt(events, t) {
  let lo = 0, hi = events.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (events[mid].t <= t) lo = mid + 1
    else hi = mid
  }
  return lo - 1
}

/** Code on screen after events[0..index]. Keeps its place, so playing forward is cheap. */
function createPlayer(events) {
  let at = -1, texts = {}, shown = null
  return (index) => {
    if (index < at) { at = -1; texts = {}; shown = null }
    while (at < index) {
      const e = events[++at]
      if (!e.p) continue
      const key = `${e.stream}|${e.p}|${e.l}`
      const text = e.k === 'open' ? e.ins ?? '' : applyEdit(texts[key] ?? '', e)
      texts[key] = text
      shown = { problemId: e.p, language: e.l, text, caret: e.k === 'edit' ? e.pos + (e.ins?.length ?? 0) : null, inserted: e.k === 'edit' ? e.ins?.length ?? 0 : 0, origin: e.origin }
    }
    return shown
  }
}

function CodeView({ shown }) {
  const caretRef = useRef(null)
  const boxRef = useRef(null)
  // Follow the cursor inside the box only; scrollIntoView would move the whole page
  useEffect(() => {
    const box = boxRef.current, caret = caretRef.current
    if (!box || !caret) return
    const b = box.getBoundingClientRect(), c = caret.getBoundingClientRect()
    if (c.top < b.top + 20 || c.bottom > b.bottom - 20) box.scrollTop += c.top - b.top - b.height / 2
    if (c.left < b.left + 20 || c.right > b.right - 20) box.scrollLeft += c.left - b.left - b.width / 2
  }, [shown])
  if (!shown) return <p className="p-4 text-sm text-gray-400">The candidate hasn’t opened a problem yet.</p>
  const { text, caret, inserted, origin } = shown
  const end = caret ?? text.length
  const start = end - inserted
  return (
    <div ref={boxRef} className="h-full overflow-auto">
    <pre className="p-4 text-xs leading-5 font-mono text-gray-200 whitespace-pre">
      {text.slice(0, start)}
      <span className={origin === 'external' ? 'bg-red-500/40' : inserted > 1 ? 'bg-blue-500/30' : ''}>{text.slice(start, end)}</span>
      {caret != null && <span ref={caretRef} className="border-l-2 border-amber-300" />}
      {text.slice(end)}
    </pre>
    </div>
  )
}

export default function CodeReplay({ sessionId, problemTitle }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(4)

  useEffect(() => {
    let cancelled = false
    editLogAPI.replay(sessionId)
      .then((r) => { if (!cancelled) { setData(r.data); setTime(r.data.events[0]?.t ?? 0) } })
      .catch(() => { if (!cancelled) setError(true) })
    return () => { cancelled = true }
  }, [sessionId])

  const events = useMemo(() => data?.events ?? [], [data])
  const player = useMemo(() => createPlayer(events), [events])
  const duration = Math.max(1, events[events.length - 1]?.t ?? 0, ...(data?.runs ?? []).map((r) => r.t))
  const index = lastIndexAt(events, time)
  const shown = useMemo(() => player(index), [player, index])

  // Stretches of time away from the window
  const absences = useMemo(() => {
    const spans = []
    let from = null
    for (const e of events) {
      if (e.k === 'away') from ??= e.t
      if (e.k === 'back' && from != null) { spans.push([from, e.t]); from = null }
    }
    if (from != null) spans.push([from, duration])
    return spans
  }, [events, duration])

  useEffect(() => {
    if (!playing) return undefined
    const timer = setInterval(() => {
      setTime((t) => {
        const next = events[lastIndexAt(events, t) + 1]
        if (!next) return duration
        const step = t + TICK_MS * speed
        return next.t - step > IDLE_SKIP_MS ? next.t - IDLE_SKIP_MS : step
      })
    }, TICK_MS)
    return () => clearInterval(timer)
  }, [playing, speed, events, duration])

  useEffect(() => { if (time >= duration) setPlaying(false) }, [time, duration])

  if (error) return <p className="text-sm text-red-500 text-center py-8">Could not load the recording.</p>
  if (!data) return <div className="flex justify-center py-10"><Loader className="animate-spin text-blue-600" /></div>

  const jump = (ms) => { setPlaying(false); setTime(Math.min(duration, Math.max(0, ms))) }
  const at = (ms) => `${Math.min(100, (ms / duration) * 100)}%`
  const away = absences.some(([a, b]) => time >= a && time < b)

  return (
    <div className="space-y-4">
      {data.recorded ? (
        <>
          <div className="rounded-xl overflow-hidden border border-gray-200">
            <div className="flex items-center justify-between gap-3 bg-gray-800 px-4 py-2 text-xs text-gray-300">
              <span className="truncate">{shown ? `${problemTitle(shown.problemId)} · ${shown.language}` : '—'}</span>
              {away && <span className="text-orange-300 font-semibold flex-shrink-0">Away from the window</span>}
            </div>
            <div className="h-80 bg-gray-900"><CodeView shown={shown} /></div>
          </div>

          <div>
            <div className="relative h-3 rounded-full bg-gray-100 overflow-hidden" aria-hidden="true">
              {absences.map(([a, b]) => (
                <span key={a} title={`Away ${fmt(b - a)}`} className="absolute inset-y-0 bg-orange-300" style={{ left: at(a), width: at(b - a), minWidth: 2 }} />
              ))}
              {data.runs.map((r, i) => (
                <span key={i} title={`Run: ${r.passed}/${r.total} passed`} className={`absolute inset-y-0 w-1 ${r.total && r.passed === r.total ? 'bg-emerald-500' : 'bg-gray-400'}`} style={{ left: at(r.t) }} />
              ))}
              {events.filter((e) => e.origin === 'external').map((e, i) => (
                <span key={i} title="Pasted from outside" className="absolute inset-y-0 w-1 bg-red-500" style={{ left: at(e.t) }} />
              ))}
            </div>
            <input
              type="range" min={0} max={duration} value={Math.min(time, duration)}
              onChange={(e) => jump(Number(e.target.value))}
              aria-label="Replay position" aria-valuetext={fmt(time)}
              className="w-full mt-1 accent-blue-600"
            />
            <div className="flex items-center gap-3 flex-wrap">
              <button
                type="button"
                onClick={() => { if (time >= duration) setTime(events[0]?.t ?? 0); setPlaying(!playing) }}
                className="flex items-center gap-1.5 bg-blue-600 text-white rounded-lg px-3 py-1.5 text-sm font-semibold hover:bg-blue-700"
              >
                {playing ? <Pause size={13} /> : <Play size={13} />} {playing ? 'Pause' : 'Play'}
              </button>
              {SPEEDS.map((s) => (
                <button key={s} type="button" onClick={() => setSpeed(s)} aria-pressed={speed === s}
                  className={`text-xs font-semibold px-2 py-1 rounded-md ${speed === s ? 'bg-gray-900 text-white' : 'text-gray-500 hover:bg-gray-100'}`}>
                  {s}×
                </button>
              ))}
              <span className="text-xs text-gray-500 font-mono">{fmt(time)} / {fmt(duration)}</span>
              <span className="ml-auto flex items-center gap-3 text-xs text-gray-500">
                <span className="flex items-center gap-1"><span className="w-2 h-2 bg-red-500 rounded-full" /> Outside paste</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 bg-orange-300 rounded-full" /> Away</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 bg-emerald-500 rounded-full" /> Tests passed</span>
              </span>
            </div>
          </div>
        </>
      ) : (
        <div className="text-center py-8 text-gray-400">
          <Video size={40} className="mx-auto mb-3 opacity-40" />
          <p className="text-sm">There is no recording for this interview.</p>
        </div>
      )}

      {data.findings.length > 0 ? (
        <div>
          <h3 className="text-sm font-semibold text-gray-900 mb-2">Worth asking about</h3>
          <div className="space-y-2">
            {data.findings.map((f, i) => (
              <button key={i} type="button" onClick={() => jump(f.t)}
                className="w-full flex items-start gap-3 text-left border border-gray-100 rounded-xl px-4 py-3 hover:bg-gray-50">
                {f.risk_level === 'high'
                  ? <AlertTriangle size={15} className="text-red-500 mt-0.5 flex-shrink-0" />
                  : <ShieldAlert size={15} className="text-orange-500 mt-0.5 flex-shrink-0" />}
                <span className="flex-1 min-w-0">
                  <span className="block text-sm font-semibold text-gray-900">{FINDING_LABELS[f.type] ?? f.type}</span>
                  <span className="block text-xs text-gray-500">{f.detail}{f.problem_id && ` · ${problemTitle(f.problem_id)}, ${f.language}`}</span>
                </span>
                <span className="text-xs text-gray-400 font-mono">{fmt(f.t)}</span>
              </button>
            ))}
          </div>
          <p className="text-xs text-gray-400 mt-3">These can all have honest explanations. Ask the candidate before drawing conclusions.</p>
        </div>
      ) : data.recorded && (
        <p className="flex items-center gap-2 text-sm text-gray-500"><CheckCircle size={14} className="text-emerald-500" /> Nothing unusual in how this code was written.</p>
      )}
    </div>
  )
}
