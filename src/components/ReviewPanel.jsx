/**
 * ReviewPanel — everything the checks found in one interview, for a person to judge.
 */
import React, { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle, Info, Loader, ShieldAlert } from 'lucide-react'
import { reviewsAPI, apiErrorMessage } from '../services/api'
import EvidencePhoto from './EvidencePhoto'
import { labelFor } from './findingLabels'

const fmt = (ms) => {
  const s = Math.floor(ms / 1000)
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

const ICONS = {
  high:   <AlertTriangle size={15} className="text-red-500 mt-0.5 flex-shrink-0" />,
  medium: <ShieldAlert size={15} className="text-orange-500 mt-0.5 flex-shrink-0" />,
  low:    <Info size={15} className="text-blue-500 mt-0.5 flex-shrink-0" />,
}

/** Signal details are JSON; findings are already sentences. */
function describe(item) {
  if (item.source !== 'signal') return item.detail
  return item.count > 1 ? `${item.count} times` : null
}

function Item({ item, problemTitle, onDecide }) {
  const [note, setNote] = useState(item.note ?? '')
  const [busy, setBusy] = useState(false)
  const decide = async (verdict) => {
    setBusy(true)
    await onDecide(item.key, verdict, note.trim() || null)
    setBusy(false)
  }
  return (
    <li className={`border rounded-xl p-4 ${item.verdict === 'explained' ? 'border-gray-100 bg-gray-50' : 'border-gray-200'}`}>
      <div className="flex items-start gap-3">
        {ICONS[item.risk_level] ?? ICONS.high}
        <div className="flex-1 min-w-0">
          <div className="flex items-baseline justify-between gap-2">
            <p className="text-sm font-semibold text-gray-900">{labelFor(item.type)}</p>
            {item.t != null && <span className="text-xs text-gray-400 font-mono">{fmt(item.t)}</span>}
          </div>
          <p className="text-xs text-gray-500">
            {[describe(item), item.problem_id && `${problemTitle(item.problem_id)}, ${item.language}`].filter(Boolean).join(' · ')}
          </p>
          {item.evidence.length > 0 && (
            <div className="flex flex-wrap gap-2 mt-2">
              {item.evidence.map((e) => (
                <EvidencePhoto key={e.id} id={e.id} label={`${e.kind === 'screen' ? 'Screen' : 'Camera'}${e.elapsed_seconds != null ? `, ${fmt(e.elapsed_seconds * 1000)}` : ''}`} />
              ))}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 mt-3">
            {[['concern', 'Concern', 'bg-red-600 text-white border-red-600'], ['explained', 'Explained', 'bg-emerald-600 text-white border-emerald-600']].map(([value, text, on]) => (
              <button key={value} type="button" disabled={busy} aria-pressed={item.verdict === value}
                onClick={() => decide(item.verdict === value ? null : value)}
                className={`text-xs font-semibold px-2.5 py-1 rounded-lg border disabled:opacity-60 ${item.verdict === value ? on : 'border-gray-200 text-gray-700 hover:bg-gray-50'}`}>
                {text}
              </button>
            ))}
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Note" maxLength={2000}
              onBlur={() => { if (item.verdict && note.trim() !== (item.note ?? '')) decide(item.verdict) }}
              className="flex-1 min-w-[8rem] text-xs border border-gray-200 rounded-lg px-2 py-1 focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
        </div>
      </div>
    </li>
  )
}

function Identity({ identity, onDecide }) {
  if (!identity.asked && !identity.face) return null
  if (!identity.face && !identity.verdict) {
    return <p className="text-xs text-gray-500">The candidate didn’t take identity photos. You can check their identity on the call instead.</p>
  }
  return (
    <section className="border border-gray-200 rounded-xl p-4">
      <h3 className="text-sm font-semibold text-gray-900">Is this the right person?</h3>
      <p className="text-xs text-gray-500">Compare the photos yourself. The ID photo is deleted as soon as you confirm a match.</p>
      <div className="flex flex-wrap gap-2 my-3">
        {identity.face && <EvidencePhoto id={identity.face} label="Candidate" className="w-56" />}
        {identity.id_document && <EvidencePhoto id={identity.id_document} label="ID" className="w-56" />}
      </div>
      <div className="flex gap-2">
        {[['match', 'Matches', 'bg-emerald-600 text-white border-emerald-600'], ['mismatch', 'Doesn’t match', 'bg-red-600 text-white border-red-600']].map(([value, text, on]) => (
          <button key={value} type="button" aria-pressed={identity.verdict === value}
            onClick={() => onDecide(identity.verdict === value ? null : value)}
            className={`text-xs font-semibold px-2.5 py-1 rounded-lg border ${identity.verdict === value ? on : 'border-gray-200 text-gray-700 hover:bg-gray-50'}`}>{text}</button>
        ))}
      </div>
    </section>
  )
}

export default function ReviewPanel({ sessionId, problemTitle, onScores }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    reviewsAPI.get(sessionId)
      .then((r) => { if (!cancelled) setData(r.data) })
      .catch((err) => { if (!cancelled) setError(apiErrorMessage(err, 'Could not load the review.')) })
    return () => { cancelled = true }
  }, [sessionId])

  const decide = async (key, verdict, note) => {
    setError('')
    try {
      const { data: next } = await reviewsAPI.decide(sessionId, key, verdict, note)
      setData(next)
      onScores?.(next.scores)
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not save your decision.'))
    }
  }

  const decideIdentity = async (verdict) => {
    setError('')
    try { setData((await reviewsAPI.decideIdentity(sessionId, verdict)).data) }
    catch (err) { setError(apiErrorMessage(err, 'Could not save your decision.')) }
  }

  if (!data) return error ? <p className="text-sm text-red-600 py-6">{error}</p> : <div className="flex justify-center py-10"><Loader className="animate-spin text-blue-600" /></div>

  return (
    <div className="space-y-4">
      <p className={`text-sm rounded-xl px-4 py-3 ${data.needs_review ? 'bg-amber-50 text-amber-900' : 'bg-emerald-50 text-emerald-900'}`}>
        {data.scores.data_quality !== 'ok'
          ? 'Too little monitoring data arrived to score this interview. Look at it yourself before relying on it.'
          : data.needs_review ? 'Some findings still need your decision.' : 'Nothing here needs your attention.'}
      </p>
      <Identity identity={data.identity} onDecide={decideIdentity} />
      {data.answers.length > 0 && (
        <section className="border border-gray-200 rounded-xl p-4">
          <h3 className="text-sm font-semibold text-gray-900">How they explained their code</h3>
          <p className="text-xs text-gray-500 mb-3">Written after submitting, with 90 seconds for each. Judge these yourself; they aren’t scored.</p>
          <ol className="space-y-4">
            {data.answers.map((a, i) => (
              <li key={i} className="text-sm">
                {a.quote && <pre className="text-xs bg-gray-50 rounded px-2 py-1 mb-1 overflow-x-auto">{a.quote}</pre>}
                <p className="font-semibold text-gray-800">{a.question}</p>
                <p className={`mt-1 whitespace-pre-wrap ${a.answer ? 'text-gray-700' : 'text-gray-400'}`}>{a.answer ?? 'No answer'}</p>
                <p className="text-xs text-gray-500 mt-1">
                  A good answer: {a.listen_for}{a.seconds != null && ` · took ${a.seconds}s`}
                  {a.pasted && <span className="text-orange-600 font-semibold"> · includes pasted text</span>}
                </p>
              </li>
            ))}
          </ol>
        </section>
      )}
      {!data.consented && <p className="text-xs text-gray-500">The candidate didn’t agree to photos being saved, so findings have no pictures. That isn’t a sign of anything.</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data.items.length ? (
        <>
          <ul className="space-y-3">
            {data.items.map((item) => <Item key={item.key} item={item} problemTitle={problemTitle} onDecide={decide} />)}
          </ul>
          <p className="text-xs text-gray-400">Findings marked Explained stop counting towards the score. All of these can have honest explanations.</p>
        </>
      ) : (
        <p className="flex items-center gap-2 text-sm text-gray-500"><CheckCircle size={14} className="text-emerald-500" /> The checks found nothing.</p>
      )}
    </div>
  )
}
