import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Volume2 } from 'lucide-react'

/** Plays a live stream's sound. Shows a button if the browser wants a click first. */
export function StreamAudio({ stream }) {
  const ref = useRef(null)
  const [blocked, setBlocked] = useState(false)

  const play = useCallback(() => {
    ref.current?.play().then(() => setBlocked(false)).catch((err) => {
      if (err.name === 'NotAllowedError') setBlocked(true)
    })
  }, [])

  useEffect(() => {
    if (!ref.current) return
    ref.current.srcObject = stream
    if (stream) play()
  }, [stream, play])

  return (
    <>
      <audio ref={ref} autoPlay />
      {blocked && stream && (
        <button type="button" onClick={play} className="flex items-center gap-1.5 bg-blue-600 text-white text-xs font-semibold px-2.5 py-1.5 rounded-lg hover:bg-blue-700">
          <Volume2 size={13} /> Turn on sound
        </button>
      )}
    </>
  )
}

/** A small bar that moves when there is sound, so people can see the microphone works. */
export function LevelMeter({ stream, label }) {
  const barRef = useRef(null)
  useEffect(() => {
    if (!stream?.getAudioTracks().length) return undefined
    const context = new AudioContext()
    const analyser = context.createAnalyser()
    analyser.fftSize = 512
    context.createMediaStreamSource(new MediaStream(stream.getAudioTracks())).connect(analyser)
    const samples = new Uint8Array(analyser.fftSize)
    const timer = setInterval(() => {
      if (context.state === 'suspended') context.resume().catch(() => {})
      analyser.getByteTimeDomainData(samples)
      const loudest = samples.reduce((m, v) => Math.max(m, Math.abs(v - 128)), 0)
      if (barRef.current) barRef.current.style.width = `${Math.min(100, (loudest / 128) * 200)}%`
    }, 100)
    return () => { clearInterval(timer); context.close() }
  }, [stream])
  return (
    <span role="img" aria-label={label} className="inline-block w-12 h-1.5 rounded-full bg-gray-200 overflow-hidden align-middle">
      <span ref={barRef} className="block h-full bg-emerald-500" style={{ width: 0 }} />
    </span>
  )
}
