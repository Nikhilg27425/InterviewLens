/**
 * useEvidence — saves a single small photo when something is flagged, if the candidate
 * agreed to it. Camera photos accompany camera flags; the shared screen is captured when
 * they leave the interview window.
 */
import { useCallback, useEffect, useRef } from 'react'
import { evidenceAPI } from '../services/api'

const MAX_WIDTH = { camera: 640, screen: 1024 }
const MIN_GAP_MS = 60000        // per kind of flag
const AWAY_DELAY_MS = 1500      // let the other window come to the front first

/** The video's current frame as a base64 JPEG, or null if there is no picture. */
export function captureFrame(video, maxWidth) {
  if (!video?.videoWidth) return null
  const scale = Math.min(1, maxWidth / video.videoWidth)
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(video.videoWidth * scale)
  canvas.height = Math.round(video.videoHeight * scale)
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.7).split(',')[1]
}

export function useEvidence({ session, screenStream, elapsedSeconds }) {
  const lastAt = useRef({})
  const elapsedRef = useRef(elapsedSeconds)
  elapsedRef.current = elapsedSeconds
  const sessionId = session?.id
  const consented = !!session?.consented_at

  const save = useCallback((type, video, kind) => {
    if (!consented) return
    const now = performance.now()
    if (now - (lastAt.current[type] ?? -Infinity) < MIN_GAP_MS) return
    const image = captureFrame(video, MAX_WIDTH[kind])
    if (!image) return
    lastAt.current[type] = now
    evidenceAPI.add(sessionId, { kind, signal_type: type, image, elapsed_seconds: elapsedRef.current })
      .catch(() => { /* the flag itself is recorded separately */ })
  }, [consented, sessionId])

  const saveStill = useCallback((type, video) => save(type, video, 'camera'), [save])

  useEffect(() => {
    if (!screenStream || !consented) return undefined
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.srcObject = screenStream
    video.play().catch(() => {})
    let timer = null
    const onBlur = () => {
      clearTimeout(timer)
      timer = setTimeout(() => save(document.hidden ? 'tab_switch' : 'window_blur', video, 'screen'), AWAY_DELAY_MS)
    }
    const onFocus = () => clearTimeout(timer)
    window.addEventListener('blur', onBlur)
    window.addEventListener('focus', onFocus)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('focus', onFocus)
      video.srcObject = null
    }
  }, [screenStream, consented, save])

  return { saveStill }
}
