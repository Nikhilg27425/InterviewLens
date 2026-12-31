/**
 * Works out, from the recording of an interview, when each character of the code was
 * written and whether it was pasted from outside.
 */
import { applyEdit, diffText } from '../hooks/editDiff'

const STARTER = -1   // code the candidate was given

export const formatTime = (ms) => {
  const s = Math.max(0, Math.floor(ms / 1000))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

/** Index of the last event at or before `t`, or -1. */
export function lastIndexAt(events, t) {
  let lo = 0, hi = events.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (events[mid].t <= t) lo = mid + 1
    else hi = mid
  }
  return lo - 1
}

const filled = (n, value) => new Array(n).fill(value)

function change(doc, edit, t, outside) {
  const { pos = 0, rm = 0, ins = '' } = edit
  return {
    text:    applyEdit(doc.text, edit),
    born:    doc.born.slice(0, pos).concat(filled(ins.length, t), doc.born.slice(pos + rm)),
    outside: doc.outside.slice(0, pos).concat(filled(ins.length, outside), doc.outside.slice(pos + rm)),
  }
}

export const given = (text = '') => ({ text, born: filled(text.length, STARTER), outside: filled(text.length, false) })

/** The document as it stands now, when the live text is ahead of the recording. */
export function catchUp(doc, text, t) {
  const edit = diffText(doc.text, text)
  return edit ? change(doc, edit, t, false) : doc
}

/**
 * Plays the events. Returns `(index) => { shown, docs }`: what was on screen after that
 * event, and every document so far by `problem|language`. Playing forward is cheap.
 */
export function createPlayer(events) {
  let at = -1, docs = {}, shown = null
  return (index) => {
    if (index < at) { at = -1; docs = {}; shown = null }
    while (at < index) {
      const e = events[++at]
      if (!e.p) continue
      const key = `${e.stream}|${e.p}|${e.l}`
      if (e.k === 'open') {
        const text = e.ins ?? ''
        docs = { ...docs, [key]: docs[key] ? catchUp(docs[key], text, e.t) : given(text) }
      } else {
        docs = { ...docs, [key]: change(docs[key] ?? given(), e, e.t, e.origin === 'external') }
      }
      shown = { problemId: e.p, language: e.l, doc: docs[key], caret: e.k === 'edit' ? (e.pos ?? 0) + (e.ins?.length ?? 0) : null }
    }
    return { shown, docs }
  }
}

/** The newest document for one problem and language (a page reload starts a new stream). */
export function documentFor(events, problemId, language) {
  const { docs } = createPlayer(events)(events.length - 1)
  const last = events.findLast((e) => e.p === problemId && e.l === language)
  return last ? docs[`${last.stream}|${problemId}|${language}`] : null
}

/** One entry per line: its text, when it was first typed (null if given) and whether it came from outside. */
export function linesOf(doc) {
  let at = 0
  return doc.text.split('\n').map((text) => {
    let t = null, typed = 0, pasted = 0
    for (let i = 0; i < text.length; i++) {
      if (text[i] === ' ' || text[i] === '\t' || text[i] === '\r') continue
      typed++
      const born = doc.born[at + i]
      if (born !== STARTER && (t === null || born < t)) t = born
      if (doc.outside[at + i]) pasted++
    }
    at += text.length + 1
    return { text, t, outside: pasted > typed / 2 }
  })
}

/** The line something that happened at `t` belongs beside: what was written then, or next. */
export function lineAt(lines, t) {
  if (t == null) return 0
  const same = lines.findIndex((l) => l.outside && l.t != null && Math.abs(l.t - t) < 2000)
  if (same >= 0) return same
  let best = -1
  lines.forEach((l, i) => { if (l.t != null && l.t >= t - 1000 && (best < 0 || l.t < lines[best].t)) best = i })
  if (best >= 0) return best
  for (let i = lines.length - 1; i >= 0; i--) if (lines[i].text.trim()) return i
  return 0
}

/** Last line of the pasted block that starts at `line`. */
export function blockEnd(lines, line) {
  let end = line
  for (let i = line + 1; i < lines.length; i++) {
    if (lines[i].outside) end = i
    else if (lines[i].text.trim()) break
  }
  return end
}

/** Which problem was on screen at `t`. */
export function problemAt(events, t) {
  for (let i = lastIndexAt(events, t); i >= 0; i--) if (events[i].p) return events[i].p
  return events.find((e) => e.p)?.p ?? null
}
