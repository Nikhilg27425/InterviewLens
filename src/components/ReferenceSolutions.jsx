/**
 * ReferenceSolutions — known answers that candidates' code is compared with.
 */
import React, { useEffect, useState } from 'react'
import { Loader, Sparkles, Trash2 } from 'lucide-react'
import { referencesAPI, apiErrorMessage } from '../services/api'
import { LANGUAGES } from '../services/judge0'

export default function ReferenceSolutions({ problemId, refreshKey }) {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState('')         // language being generated
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [openId, setOpenId] = useState(null)

  const load = () => referencesAPI.list(problemId)
    .then((r) => setData(r.data))
    .catch((err) => setError(apiErrorMessage(err, 'Could not load the reference solutions.')))

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load() }, [problemId, refreshKey])

  const generate = async (language) => {
    setBusy(language)
    setError('')
    setMessage('')
    try {
      const { data: r } = await referencesAPI.generate(problemId, language)
      setMessage(r.added.length
        ? `Added ${r.added.length} ${language} answer${r.added.length === 1 ? '' : 's'}${r.rejected ? `. ${r.rejected} failed the tests and ${r.rejected === 1 ? 'was' : 'were'} dropped` : ''}.`
        : `None of the ${language} answers passed the tests, so nothing changed.`)
      await load()
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not generate answers.'))
    } finally {
      setBusy('')
    }
  }

  const remove = async (id) => {
    try {
      await referencesAPI.remove(problemId, id)
      await load()
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not delete it.'))
    }
  }

  if (!data) return error ? <p className="text-sm text-red-600">{error}</p> : <Loader size={16} className="animate-spin text-blue-600" />

  return (
    <div className="space-y-3">
      {data.references.length ? (
        <ul className="border border-gray-100 rounded-xl divide-y divide-gray-100">
          {data.references.map((r) => (
            <li key={r.id}>
              <div className="flex items-center gap-3 px-3 py-2 text-sm">
                <span className="text-xs font-semibold text-gray-500 w-20 flex-shrink-0">{r.language}</span>
                <button type="button" onClick={() => setOpenId(openId === r.id ? null : r.id)} aria-expanded={openId === r.id}
                  className="flex-1 min-w-0 truncate text-left text-gray-800 hover:text-blue-600">{r.label}</button>
                <button type="button" onClick={() => remove(r.id)} aria-label={`Delete ${r.label}`} className="text-gray-300 hover:text-red-500"><Trash2 size={13} /></button>
              </div>
              {openId === r.id && <pre className="mx-3 mb-3 p-3 max-h-64 overflow-auto rounded-lg bg-gray-900 text-gray-100 text-xs">{r.code}</pre>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-gray-400">No saved solutions. Code is still compared with your earlier candidates’ submissions.</p>
      )}

      <div className="flex items-center gap-2 flex-wrap">
        <span className="flex items-center gap-1 text-xs font-semibold text-gray-600"><Sparkles size={12} /> Generate AI answers:</span>
        {LANGUAGES.map((l) => (
          <button key={l} type="button" disabled={!data.ai_enabled || !!busy} onClick={() => generate(l)}
            className="flex items-center gap-1 text-xs font-semibold border border-gray-200 rounded-lg px-2.5 py-1.5 text-gray-700 hover:bg-gray-50 disabled:opacity-50">
            {busy === l && <Loader size={11} className="animate-spin" />}{l}
          </button>
        ))}
      </div>
      <p className="text-xs text-gray-400">
        {data.ai_enabled
          ? 'Asks Claude for the answers a candidate would get from an AI assistant, and keeps those that pass every test. Takes up to a minute.'
          : 'AI answers are off. Set ANTHROPIC_API_KEY on the server to turn them on.'}
      </p>
      {message && <p className="text-sm text-emerald-600">{message}</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  )
}
