/** Questions worth asking about the candidate's code, shown under the lines they concern. */
import React, { useEffect, useState } from 'react'
import { followUpsAPI, apiErrorMessage } from '../services/api'

export default function FollowUps({ sessionId, problemId, language, name, onSend, onClose }) {
  const [questions, setQuestions] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    setQuestions(null)
    setError('')
    followUpsAPI.suggest(sessionId, problemId, language)
      .then(({ data }) => { if (!cancelled) setQuestions(data.questions) })
      .catch((err) => { if (!cancelled) setError(apiErrorMessage(err, 'Could not suggest questions.')) })
    return () => { cancelled = true }
  }, [sessionId, problemId, language, attempt])

  return (
    <section aria-label="Questions to ask" aria-live="polite">
      {!questions && !error && <p className="text-base text-muted">Reading the code for good questions.</p>}
      {error && <p className="text-base text-risk">{error}</p>}
      <ul className="space-y-5">
        {questions?.map((q, i) => (
          <li key={i}>
            {q.quote && <pre className="font-mono text-sm text-muted overflow-x-auto mb-1">{q.quote}</pre>}
            <p className="text-xl font-semibold">{q.question}</p>
            <p className="text-base text-muted mt-1">A good answer: {q.listen_for}</p>
            <button type="button" className="btn btn-action mt-3" onClick={() => onSend(q.question)}>Send to {name}</button>
          </li>
        ))}
      </ul>
      <div className="flex gap-1 mt-2 -ml-[17px]">
        {(questions || error) && <button type="button" className="btn btn-quiet" onClick={() => setAttempt((n) => n + 1)}>{error ? 'Try again' : 'Suggest others'}</button>}
        <button type="button" className="btn btn-quiet" onClick={onClose}>Close</button>
      </div>
    </section>
  )
}
