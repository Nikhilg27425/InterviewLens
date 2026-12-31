/**
 * useCameraChecks — watches the candidate's own camera for faces and phones.
 *
 * Returns 'loading' | 'ok' | 'no_face' | 'multiple_faces' | 'phone_detected' | 'unavailable'.
 * The candidate sees this status, so they can fix bad lighting before it counts.
 */
import { useEffect, useRef, useState } from 'react'
import { createGazeTracker, headTurn } from './gaze'
import { createCondition, createDetector, isVirtualCamera } from './cameraChecks'

const SAMPLE_MS = 3000

/** `onFlag(type, video)` is called with the frame that raised a flag still showing. */
export function useCameraChecks({ stream, report, onFlag, gaze = true }) {
  const [status, setStatus] = useState('loading')
  const reportRef = useRef(report)
  reportRef.current = report
  const flagRef = useRef(onFlag)
  flagRef.current = onFlag

  useEffect(() => {
    if (!stream) return undefined
    const video = document.createElement('video')
    video.muted = true
    video.playsInline = true
    video.srcObject = stream
    video.play().catch(() => {})

    let detector = null
    let timer = null
    let stopped = false
    const gazeTracker = createGazeTracker()
    const conditions = {
      no_face:        createCondition({ needed: 4 }),    // ~12s: people look away and lean out
      multiple_faces: createCondition({ needed: 2 }),
      phone_detected: createCondition({ needed: 2 }),
    }

    const sample = () => {
      // A hidden tab may hand out stale frames; being away is reported separately
      if (document.hidden || video.readyState < 2) return
      let seen
      try { seen = detector.look(video) } catch (err) {
        console.error('[camera] check failed', err)
        setStatus('unavailable')
        return
      }
      const now = performance.now()
      const others = Math.max(seen.faces, seen.people)
      const present = {
        multiple_faces: others > 1,
        phone_detected: seen.phone,
        no_face:        seen.faces === 0,
      }
      for (const [type, condition] of Object.entries(conditions)) {
        if (condition.update(present[type], now)) {
          reportRef.current(type, type === 'multiple_faces' ? { people: others } : null)
          flagRef.current?.(type, video)
        }
      }
      const looks = gazeTracker.update(seen.faces === 1 && seen.matrix ? headTurn(seen.matrix) : null, now)
      if (looks) {
        reportRef.current('looking_away', { times: looks })
        flagRef.current?.('looking_away', video)
      }
      setStatus(Object.keys(present).find((type) => present[type]) ?? 'ok')
    }

    createDetector({ gaze })
      .then((d) => {
        if (stopped) { d.close(); return }
        detector = d
        sample()
        timer = setInterval(sample, SAMPLE_MS)
      })
      .catch((err) => {
        console.error('[camera] detection unavailable', err)
        if (!stopped) setStatus('unavailable')
      })

    // The camera was unplugged, switched off or taken over by another app
    const track = stream.getVideoTracks()[0]
    if (isVirtualCamera(track?.label)) reportRef.current('virtual_camera', { camera: track.label })
    const onEnded = () => reportRef.current('camera_off', { reason: 'stopped' })
    let muteTimer = null
    const onMute = () => { muteTimer = setTimeout(() => reportRef.current('camera_off', { reason: 'no picture' }), 5000) }
    const onUnmute = () => clearTimeout(muteTimer)
    track?.addEventListener('ended', onEnded)
    track?.addEventListener('mute', onMute)
    track?.addEventListener('unmute', onUnmute)

    return () => {
      stopped = true
      clearInterval(timer)
      clearTimeout(muteTimer)
      track?.removeEventListener('ended', onEnded)
      track?.removeEventListener('mute', onMute)
      track?.removeEventListener('unmute', onUnmute)
      video.srcObject = null
      detector?.close()
    }
  }, [stream, gaze])

  return status
}
