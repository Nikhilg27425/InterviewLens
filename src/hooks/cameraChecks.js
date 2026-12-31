/**
 * Face and phone detection. Runs entirely in the candidate's browser: frames are
 * analysed in memory, never uploaded or stored. Only the result is reported.
 * It counts faces; it doesn't recognise people or read expressions.
 */
import loaderUrl from '@mediapipe/tasks-vision/vision_wasm_internal.js?url'
import binaryUrl from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url'

const MODELS = 'https://storage.googleapis.com/mediapipe-models'
const FACE_MODEL = import.meta.env.VITE_FACE_MODEL_URL ||
  `${MODELS}/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite`
const OBJECT_MODEL = import.meta.env.VITE_OBJECT_MODEL_URL ||
  `${MODELS}/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite`

// On sample photos 0.4 found nearly twice as many phones as 0.5 with almost no false alarms.
// Expect it to miss small, blurred or partly hidden phones.
const MIN_SCORE = { 'cell phone': 0.4, person: 0.5 }

/**
 * Loads the models. Returns look(video) => { faces, people, phone }.
 * The face model only sees faces near the camera; `people` catches someone further back.
 */
export async function createDetector() {
  const { FaceDetector, ObjectDetector } = await import('@mediapipe/tasks-vision')
  const files = { wasmLoaderPath: loaderUrl, wasmBinaryPath: binaryUrl }
  const face = await FaceDetector.createFromOptions(files, {
    baseOptions: { modelAssetPath: FACE_MODEL }, runningMode: 'VIDEO', minDetectionConfidence: 0.5,
  })
  let objects
  try {
    objects = await ObjectDetector.createFromOptions(files, {
      baseOptions: { modelAssetPath: OBJECT_MODEL }, runningMode: 'VIDEO',
      scoreThreshold: Math.min(...Object.values(MIN_SCORE)), categoryAllowlist: Object.keys(MIN_SCORE), maxResults: 6,
    })
  } catch (err) {
    face.close()
    throw err
  }
  return {
    look(video) {
      const now = performance.now()
      const found = objects.detectForVideo(video, now).detections
        .map((d) => d.categories[0])
        .filter((c) => c.score >= MIN_SCORE[c.categoryName])
        .map((c) => c.categoryName)
      return {
        faces:  face.detectForVideo(video, now).detections.length,
        people: found.filter((name) => name === 'person').length,
        phone:  found.includes('cell phone'),
      }
    },
    close() { face.close(); objects.close() },
  }
}

/**
 * Turns noisy yes/no samples into events. A condition must hold for `needed` samples in
 * a row to start (one missed sample is forgiven), and is reported again every `repeatMs`
 * while it lasts.
 */
export function createCondition({ needed, repeatMs = 60000 }) {
  let streak = 0      // one missed sample is forgiven
  let clear = 0
  let active = false
  let reportedAt = 0
  return {
    get active() { return active },
    /** Returns true when this sample should be reported. */
    update(present, now) {
      if (present) { streak++; clear = 0 } else { clear++; if (clear >= 2) { streak = 0; active = false } }
      if (streak < needed || !present) return false
      if (active && now - reportedAt < repeatMs) return false
      active = true
      reportedAt = now
      return true
    },
  }
}
