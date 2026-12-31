import React, { useEffect, useState } from 'react'
import { evidenceAPI } from '../services/api'

/** One saved photo. Click to enlarge. */
export default function EvidencePhoto({ id, label, onDeleted, className = 'w-[178px]' }) {
  const [url, setUrl] = useState(null)
  const [gone, setGone] = useState(false)
  const [big, setBig] = useState(false)

  useEffect(() => {
    let objectUrl = null
    let cancelled = false
    setGone(false)
    evidenceAPI.image(id)
      .then(({ data }) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(data)
        setUrl(objectUrl)
      })
      .catch(() => { if (!cancelled) setGone(true) })
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [id])

  const remove = async () => {
    if (!window.confirm('Delete this photo? This can’t be undone.')) return
    try { await evidenceAPI.remove(id); setGone(true); onDeleted?.() } catch { /* still there */ }
  }

  if (gone || !url) {
    return <div className={`${className} aspect-video bg-slot text-sm flex items-center justify-center`}>{gone ? 'Deleted' : 'Loading'}</div>
  }
  return (
    <figure className={className}>
      <button type="button" onClick={() => setBig(true)} aria-label={`Enlarge: ${label}`} className="block w-full cursor-zoom-in">
        <img src={url} alt={label} className="w-full aspect-video object-cover bg-slot" />
      </button>
      <figcaption className="flex items-center justify-between text-xs text-muted">
        {label}
        <button type="button" onClick={remove} aria-label={`Delete photo: ${label}`} className="min-h-[32px] underline underline-offset-2 hover:text-risk">Delete</button>
      </figcaption>
      {big && (
        <div role="dialog" aria-modal="true" aria-label={label} onClick={() => setBig(false)} className="fixed inset-0 z-50 bg-black/80 flex flex-col p-4 sm:p-8">
          <button type="button" autoFocus onKeyDown={(e) => e.key === 'Escape' && setBig(false)} className="btn btn-action self-end mb-3">Close</button>
          <img src={url} alt={label} className="flex-1 min-h-0 w-full object-contain" />
        </div>
      )}
    </figure>
  )
}
