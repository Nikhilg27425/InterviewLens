/**
 * useScreenShare — the candidate's shared screen.
 *
 * Kept outside React because sharing starts in the waiting room (browsers only allow it
 * after a click) and has to survive the move to the interview page. A page reload ends
 * it, and the candidate is asked to share again.
 */
import { useSyncExternalStore } from 'react'

let stream = null
const listeners = new Set()

function set(next) {
  stream = next
  listeners.forEach((fn) => fn())
}

export const canShareScreen = () => !!navigator.mediaDevices?.getDisplayMedia

/** Must be called from a click. Throws an Error with a message for the candidate. */
export async function startScreenShare() {
  if (stream) return stream
  let next
  try {
    next = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: 'monitor', frameRate: { ideal: 5, max: 10 } },
      audio: false,
      monitorTypeSurfaces: 'include',
      selfBrowserSurface: 'exclude',
      surfaceSwitching: 'exclude',
    })
  } catch (err) {
    throw new Error(err.name === 'NotAllowedError'
      ? 'Screen sharing was cancelled or blocked. Choose “Entire screen” and press Share.'
      : 'Your browser could not share the screen.')
  }
  const track = next.getVideoTracks()[0]
  // Firefox doesn't say what was shared; the interviewer can see for themselves
  const surface = track.getSettings().displaySurface
  if (surface && surface !== 'monitor') {
    next.getTracks().forEach((t) => t.stop())
    throw new Error('That shares only one window or tab. Choose “Entire screen” instead.')
  }
  track.contentHint = 'detail'   // sharp text matters more than smooth motion
  track.addEventListener('ended', () => { if (stream === next) set(null) })
  set(next)
  return next
}

export function stopScreenShare() {
  stream?.getTracks().forEach((t) => t.stop())
  if (stream) set(null)
}

export function useScreenShare() {
  return useSyncExternalStore((fn) => { listeners.add(fn); return () => listeners.delete(fn) }, () => stream)
}

/** True with more than one monitor, false with one, null when the browser won't say. */
export const hasExtraMonitor = () => window.screen.isExtended ?? null
