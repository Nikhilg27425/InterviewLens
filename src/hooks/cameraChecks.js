/**
 * Face and phone detection. Runs entirely in the candidate's browser: frames are
 * analysed in memory, never uploaded or stored. Only the result is reported.
 * It counts faces; it doesn't recognise people or read expressions.
 */
import loaderUrl from '@mediapipe/tasks-vision/vision_wasm_internal.js?url'
import binaryUrl from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url'

// Served from our own site (public/models), so blocking Google doesn't disable the checks.
// From https://storage.googleapis.com/mediapipe-models, Apache-2.0.
const FACE_MODEL = import.meta.env.VITE_FACE_MODEL_URL || '/models/blaze_face_short_range.tflite'
const OBJECT_MODEL = import.meta.env.VITE_OBJECT_MODEL_URL || '/models/efficientdet_lite0.tflite'
const LANDMARK_MODEL = import.meta.env.VITE_LANDMARK_MODEL_URL || '/models/face_landmarker.task'

// Names that virtual cameras give themselves. Many people use them for backgrounds.
const VIRTUAL_CAMERA = /\b(obs|virtual|manycam|snap camera|xsplit|mmhmm|droidcam|epoccam|camtwist|splitcam)\b/i
export const isVirtualCamera = (label = '') => VIRTUAL_CAMERA.test(label)

// On sample photos 0.4 found nearly twice as many phones as 0.5 with almost no false alarms.
// Expect it to miss small, blurred or partly hidden phones.
const MIN_SCORE = { 'cell phone': 0.4, person: 0.5 }

/**
 * Loads the models. Returns look(video) => { faces, people, phone, matrix }.
 * The face model only sees faces near the camera; `people` catches someone further back.
 */
export async function createDetector({ gaze = true } = {}) {
  const { FaceDetector, FaceLandmarker, ObjectDetector } = await import('@mediapipe/tasks-vision')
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
  // Only the direction of the head is read. Expressions are never requested. This is a minor
  // hint, so the other checks go on without it if it fails.
  const landmarks = gaze && await FaceLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: LANDMARK_MODEL }, runningMode: 'VIDEO', numFaces: 1,
    outputFacialTransformationMatrixes: true, outputFaceBlendshapes: false,
  }).catch((err) => { console.error('[camera] head direction unavailable', err); return null })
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
        matrix: landmarks ? landmarks.detectForVideo(video, now).facialTransformationMatrixes?.[0]?.data ?? null : null,
      }
    },
    close() { face.close(); objects.close(); if (landmarks) landmarks.close() },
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
