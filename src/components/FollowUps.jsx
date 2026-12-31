/**
 * FollowUps — questions to ask about the code on screen. `prompt` is the latest
 * finding worth asking about, if there is one.
 */
import React, { useState } from 'react'
import { Loader, MessageCircleQuestion } from 'lucide-react'
import { followUpsAPI, apiErrorMessage } from '../services/api'

export default function FollowUps({ sessionId, problemId, language, prompt, onAsked, onUse }) {
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const suggest = async () => {
    setLoading(true)
    setError('')
    try {
      const target = prompt?.problemId ? prompt : { problemId, language }
      const { data } = await followUpsAPI.suggest(sessionId, target.problemId, target.language)
      setResult(data)
      onAsked()
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not suggest questions.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="p-3 border-b border-gray-100 flex-shrink-0 max-h-80 overflow-y-auto">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-bold text-gray-900 flex items-center gap-1.5">
          <MessageCircleQuestion size={13} className="text-blue-600" /> Follow-up questions
        </h3>
        <button type="button" onClick={suggest} disabled={loading}
          className={`flex items-center gap-1 text-xs font-semibold rounded-lg px-2 py-1 disabled:opacity-60 ${prompt ? 'bg-blue-600 text-white hover:bg-blue-700' : 'border border-gray-200 text-gray-700 hover:bg-gray-50'}`}>
          {loading && <Loader size={11} className="animate-spin" />} {result ? 'New ones' : 'Suggest'}
        </button>
      </div>
      {prompt && <p className="text-xs text-gray-600 mt-1.5">{prompt.detail}. Ask how it works.</p>}
      {error && <p className="text-xs text-red-600 mt-1.5">{error}</p>}
      {result && (
        <ul className="space-y-2 mt-2">
          {result.questions.map((q, i) => (
            <li key={i} className="border border-gray-100 rounded-lg p-2">
              {q.quote && <pre className="text-[11px] bg-gray-50 rounded px-1.5 py-1 mb-1 overflow-x-auto">{q.quote}</pre>}
              <p className="text-xs text-gray-800 leading-relaxed">{q.question}</p>
              <p className="text-[11px] text-gray-500 mt-1">Listen for: {q.listen_for}</p>
              <button type="button" onClick={() => onUse(q.question)} className="text-[11px] font-semibold text-blue-600 hover:underline mt-1">Put in chat</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
