/**
 * useEditRecorder — records how the candidate's code is written.
 *
 * Every change is logged as a small edit and uploaded in numbered batches every few
 * seconds. When nothing happens an empty batch is sent as a heartbeat, so the server can
 * tell "thinking" from "not being recorded". Batches wait in a queue while offline and
 * are sent strictly in order.
 *
 * Usage:
 *   const recorder = useEditRecorder({ sessionId, enabled })
 *   recorder.open(problemId, language, code)          // the editor now shows this
 *   recorder.edit(problemId, language, code, source)  // the code changed
 *   await recorder.flush()                            // before leaving the page
 */
import { useEffect, useRef } from 'react'
import { editLogAPI } from '../services/api'
import { diffText } from './editDiff'

const BATCH_MS = 3000
const HEARTBEAT_MS = 10000
const RETRY_MS = 5000
const MAX_EVENTS = 2000

const newStreamId = () =>
  crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')

export function createRecorder(sessionId, upload = editLogAPI.record) {
  const stream = newStreamId()
  const now = () => performance.now()
  const texts = {}          // `${problem}|${language}` -> last known code
  let events = []
  let queue = []
  let seq = 0
  let lastBatchAt = -Infinity
  let away = false
  let stopped = false
  let sending = null
  let readChecks = () => null   // current state of the camera, detector and screen share

  const cut = () => {
    if (stopped) return
    do {
      queue.push({ stream, seq: ++seq, made: now(), checks: readChecks(), events: events.splice(0, MAX_EVENTS) })
    } while (events.length)
    lastBatchAt = now()
  }

  const drain = async () => {
    while (queue.length) {
      const batch = queue[0]
      try {
        await upload(sessionId, { ...batch, sent: now() })
      } catch (err) {
        const status = err.response?.status
        // The interview is over, or we're signed out: nothing more will be accepted
        if ([401, 403, 404, 410].includes(status)) { stopped = true; queue = []; return }
        // Offline, rate limited or a server hiccup: keep the order and try again later
        if (status !== 422) throw err
        console.error('[recorder] batch rejected', err.response?.data)
      }
      queue.shift()
    }
  }

  const send = () => {
    sending ??= drain().finally(() => { sending = null })
    return sending
  }

  let retryAt = 0
  const tick = () => {
    if (events.length || now() - lastBatchAt >= HEARTBEAT_MS) cut()
    if (queue.length && now() >= retryAt) send().catch(() => { retryAt = now() + RETRY_MS })
  }

  const setAway = (next) => {
    if (away === next) return
    away = next
    events.push({ k: next ? 'away' : 'back', t: now() })
  }

  const recorder = {
    /** `read` returns { camera, detector, screen }, sent with every batch. */
    setChecks(read) { readChecks = read },
    open(problemId, language, code) {
      const key = `${problemId}|${language}`
      if (texts[key] === code) return
      texts[key] = code
      events.push({ k: 'open', t: now(), p: problemId, l: language, ins: code })
    },
    edit(problemId, language, code, source) {
      const key = `${problemId}|${language}`
      if (texts[key] === undefined) { recorder.open(problemId, language, code); return }
      const change = diffText(texts[key], code)
      if (!change) return
      texts[key] = code
      events.push({ k: 'edit', t: now(), p: problemId, l: language, ...change, ...(source ? { src: source } : {}) })
    },
    /** Upload everything now. Resolves even if the network is down. */
    async flush(timeoutMs = 5000) {
      if (events.length) cut()
      const uploaded = (async () => { while (queue.length) await send() })().catch(() => {})
      await Promise.race([uploaded, new Promise((r) => setTimeout(r, timeoutMs))])
    },
    start() {
      const onVisibility = () => setAway(document.hidden || !document.hasFocus())
      const onBlur = () => setAway(true)
      const onFocus = () => setAway(false)
      const onHide = () => { recorder.flush() }
      window.addEventListener('blur', onBlur)
      window.addEventListener('focus', onFocus)
      window.addEventListener('pagehide', onHide)
      document.addEventListener('visibilitychange', onVisibility)
      const timer = setInterval(tick, BATCH_MS)
      tick()
      return () => {
        clearInterval(timer)
        window.removeEventListener('blur', onBlur)
        window.removeEventListener('focus', onFocus)
        window.removeEventListener('pagehide', onHide)
        document.removeEventListener('visibilitychange', onVisibility)
        recorder.flush()
      }
    },
  }
  return recorder
}

export function useEditRecorder({ sessionId, enabled = true }) {
  const ref = useRef(null)
  if (!ref.current) ref.current = createRecorder(sessionId)
  useEffect(() => (enabled ? ref.current.start() : undefined), [enabled])
  return ref.current
}
