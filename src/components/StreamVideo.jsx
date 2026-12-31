import React, { useEffect, useRef } from 'react'

/** A muted <video> showing a live MediaStream. */
export default function StreamVideo({ stream, className }) {
  const ref = useRef(null)
  useEffect(() => { if (ref.current) ref.current.srcObject = stream }, [stream])
  return <video ref={ref} autoPlay playsInline muted className={className} />
}
