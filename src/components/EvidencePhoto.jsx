import React, { useEffect, useState } from 'react'
import { ImageOff, Loader, Trash2 } from 'lucide-react'
import { evidenceAPI } from '../services/api'

/** One saved photo. Click to enlarge. */
export default function EvidencePhoto({ id, label, onDeleted, className = 'w-40' }) {
  const [url, setUrl] = useState(null)
  const [gone, setGone] = useState(false)
  const [big, setBig] = useState(false)

  useEffect(() => {
    let objectUrl = null
    let cancelled = false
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

  if (gone) return <div className={`${className} aspect-video rounded-lg bg-gray-50 text-gray-400 text-xs flex items-center justify-center gap-1`}><ImageOff size={13} /> Deleted</div>
  if (!url) return <div className={`${className} aspect-video rounded-lg bg-gray-50 flex items-center justify-center`}><Loader size={14} className="animate-spin text-gray-400" /></div>
  return (
    <figure className={className}>
      <button type="button" onClick={() => setBig(true)} className="block w-full">
        <img src={url} alt={label} className="w-full rounded-lg border border-gray-200" />
      </button>
      <figcaption className="flex items-center justify-between text-[11px] text-gray-500 mt-0.5">
        {label}
        <button type="button" onClick={remove} aria-label={`Delete photo: ${label}`} className="text-gray-300 hover:text-red-500"><Trash2 size={12} /></button>
      </figcaption>
      {big && (
        <div role="dialog" aria-label={label} onClick={() => setBig(false)} className="fixed inset-0 z-50 bg-black/90 flex flex-col p-4">
          <button type="button" autoFocus onKeyDown={(e) => e.key === 'Escape' && setBig(false)}
            className="self-end text-white text-sm font-semibold px-3 py-1.5 mb-2 border border-white/30 rounded-lg">Close</button>
          <img src={url} alt={label} className="flex-1 min-h-0 w-full object-contain" />
        </div>
      )}
    </figure>
  )
}
