/** Plays back how the code was written, with pastes, time away and test runs marked. */
import React, { useEffect, useMemo, useState } from 'react'
import { formatTime, lastIndexAt } from '../services/authorship'

const SPEEDS = [1, 4, 16]
const TICK_MS = 100
const IDLE_SKIP_MS = 3000   // pauses longer than this are cut short during playback

/** Position and playback for one recording. */
export function useReplay(recording) {
  const events = useMemo(() => recording?.events ?? [], [recording])
  const duration = Math.max(1, events[events.length - 1]?.t ?? 0, ...(recording?.runs ?? []).map((r) => r.t))
  const [time, setTime] = useState(Infinity)   // opens on the finished code
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(4)
  const at = Math.min(time, duration)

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

  return {
    events, duration, time: at, atEnd: at >= duration, playing, speed, setSpeed,
    seek: (ms) => { setPlaying(false); setTime(Math.max(0, ms)) },
    playFrom: (ms) => { setTime(Math.max(0, ms)); setPlaying(true) },
    toggle: () => { if (!playing && at >= duration) setTime(events[0]?.t ?? 0); setPlaying(!playing) },
  }
}

const Key = ({ className, children }) => <span className="inline-flex items-center gap-[7px]"><span className={`w-2.5 h-3 ${className}`} />{children}</span>

export default function ReplayBar({ replay, runs }) {
  const { events, duration, time, playing, speed } = replay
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
  const place = (from, to = from) => ({ left: `${Math.min(100, (from / duration) * 100)}%`, width: `${((to - from) / duration) * 100}%`, minWidth: 3 })

  return (
    <div className="flex flex-wrap md:flex-nowrap items-start gap-x-4 gap-y-2">
      <button type="button" onClick={replay.toggle} className="btn btn-action w-[84px]">{playing ? 'Pause' : 'Play'}</button>
      <div className="flex-1 min-w-[220px] pt-1">
        <div aria-hidden="true" className="relative h-3 mx-2 bg-gray-200 overflow-hidden">
          {absences.map(([a, b]) => <span key={a} title={`Away for ${formatTime(b - a)}`} className="absolute inset-y-0 bg-muted" style={place(a, b)} />)}
          {events.filter((e) => e.origin === 'external').map((e, i) => <span key={i} title="Pasted from outside" className="absolute inset-y-0 bg-link" style={place(e.t)} />)}
          {runs.map((r, i) => <span key={i} title={`Ran the tests: ${r.passed} of ${r.total} passed`} className="absolute inset-y-0 bg-ink" style={place(r.t)} />)}
        </div>
        <input type="range" min={0} max={Math.ceil(duration)} value={Math.round(time)} onChange={(e) => replay.seek(Number(e.target.value))}
          aria-label="Replay position" aria-valuetext={formatTime(time)} className="replay-range" />
        <p className="flex flex-wrap gap-x-[18px] mx-2 mt-0.5 text-xs text-muted">
          <Key className="bg-link">Pasted</Key><Key className="bg-muted">Away</Key><Key className="bg-ink">Ran the tests</Key>
        </p>
      </div>
      <p className="text-sm leading-[44px] whitespace-nowrap"><span className="font-medium">{formatTime(time)}</span> <span className="text-muted">of {formatTime(duration)}</span></p>
      <div role="group" aria-label="Replay speed" className="flex">
        {SPEEDS.map((s) => <button key={s} type="button" onClick={() => replay.setSpeed(s)} aria-label={`Speed ${s}×`} aria-pressed={speed === s} className="seg !text-sm min-w-[44px] justify-center">{s}×</button>)}
      </div>
    </div>
  )
}
