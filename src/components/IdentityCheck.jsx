/**
 * IdentityCheck — the candidate takes a photo of themselves and one of their ID, for the
 * interviewer to compare by eye. There is no automatic face matching.
 */
import React, { useEffect, useRef, useState } from 'react'
import { Camera, CheckCircle, Loader } from 'lucide-react'
import { evidenceAPI, apiErrorMessage } from '../services/api'
import { captureFrame } from '../hooks/useEvidence'

const STEPS = [
  { kind: 'face', title: 'Your face', hint: 'Look at the camera with good light on your face.' },
  { kind: 'id_document', title: 'Your photo ID', hint: 'Hold it close to the camera. Cover the ID number with your finger; only the photo and name are needed.' },
]

export default function IdentityCheck({ sessionId, done, onDone }) {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState(0)
  const [shot, setShot] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const stop = () => {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
  }
  useEffect(() => stop, [])

  const start = async () => {
    setError('')
    try {
      streamRef.current = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } } })
      setOpen(true)
    } catch {
      setError('The camera could not be started.')
    }
  }
  useEffect(() => {
    if (open && !shot && videoRef.current) videoRef.current.srcObject = streamRef.current
  }, [open, shot, step])

  const save = async () => {
    setBusy(true)
    setError('')
    try {
      await evidenceAPI.addIdentity(sessionId, { kind: STEPS[step].kind, image: shot, consent: true })
      setShot(null)
      if (step + 1 < STEPS.length) setStep(step + 1)
      else { stop(); setOpen(false); onDone() }
    } catch (err) {
      setError(apiErrorMessage(err, 'The photo could not be saved.'))
    } finally {
      setBusy(false)
    }
  }

  const button = 'text-sm font-semibold px-4 py-2 rounded-lg disabled:opacity-50'
  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="font-bold text-gray-900">Confirm who you are</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            Two photos for your interviewer to compare: your face and your ID. They are deleted after 30 days at the latest.
          </p>
        </div>
        {done ? (
          <span className="flex items-center gap-1.5 text-sm font-semibold text-emerald-700"><CheckCircle size={16} /> Done</span>
        ) : !open && (
          <button type="button" onClick={start} className={`${button} flex items-center gap-2 bg-blue-600 text-white hover:bg-blue-700 flex-shrink-0`}>
            <Camera size={15} /> Take photos
          </button>
        )}
      </div>
      {open && (
        <div className="mt-4">
          <p className="text-sm font-semibold text-gray-800">{step + 1} of {STEPS.length}: {STEPS[step].title}</p>
          <p className="text-xs text-gray-500 mb-2">{STEPS[step].hint}</p>
          {shot
            ? <img src={`data:image/jpeg;base64,${shot}`} alt={`Preview: ${STEPS[step].title}`} className="w-full max-w-md rounded-lg" />
            : <video ref={videoRef} autoPlay playsInline muted className="w-full max-w-md rounded-lg bg-black" />}
          <div className="flex gap-2 mt-3">
            {shot ? (
              <>
                <button type="button" disabled={busy} onClick={() => setShot(null)} className={`${button} border border-gray-200 text-gray-700`}>Retake</button>
                <button type="button" disabled={busy} onClick={save} className={`${button} bg-blue-600 text-white flex items-center gap-2`}>
                  {busy && <Loader size={13} className="animate-spin" />} Use this photo
                </button>
              </>
            ) : (
              <button type="button" onClick={() => setShot(captureFrame(videoRef.current, 1024))} className={`${button} bg-blue-600 text-white`}>Take photo</button>
            )}
          </div>
        </div>
      )}
      {error && <p className="text-sm text-red-600 mt-2">{error}</p>}
    </div>
  )
}
