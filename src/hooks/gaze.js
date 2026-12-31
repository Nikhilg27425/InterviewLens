/**
 * A weak hint that someone keeps looking to one side, for example at a second screen.
 * Compares the head's direction with that person's own usual direction. Looking down
 * (keyboard, notes) and brief glances are normal and ignored.
 */
const TURN_DEGREES = 25
const LONG_LOOK_SAMPLES = 3            // ~9s
const BASELINE_SAMPLES = 20            // ~1 min before anything can count
const LOOKS = 4                        // long looks to the same side…
const WINDOW_MS = 10 * 60 * 1000       // …within this time

/** Left/right angle of the head in degrees, from MediaPipe's 4x4 face matrix. */
export const headTurn = (matrix) => (Math.atan2(matrix[8], matrix[10]) * 180) / Math.PI

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)]

export function createGazeTracker() {
  const history = []
  let side = 0
  let held = 0
  let looks = []       // { side, at }
  return {
    /** `turn` in degrees, or null when no face was seen. Returns how many looks to report, or 0. */
    update(turn, now) {
      if (turn == null) { held = 0; side = 0; return 0 }
      history.push(turn)
      if (history.length > 200) history.shift()
      if (history.length < BASELINE_SAMPLES) return 0

      const away = turn - median(history)
      const next = Math.abs(away) > TURN_DEGREES ? Math.sign(away) : 0
      held = next && next === side ? held + 1 : next ? 1 : 0
      side = next
      if (held !== LONG_LOOK_SAMPLES) return 0     // count each long look once

      looks = [...looks.filter((l) => now - l.at < WINDOW_MS), { side, at: now }]
      const same = looks.filter((l) => l.side === side).length
      if (same < LOOKS) return 0
      looks = []
      return same
    },
  }
}
