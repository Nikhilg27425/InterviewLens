import React, { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import EvidencePhoto from '../components/EvidencePhoto'
import InviteControls from '../components/InviteControls'
import Loading from '../components/Loading'
import MarkedCode, { highlight } from '../components/MarkedCode'
import ReplayBar, { useReplay } from '../components/ReplayBar'
import { labelFor } from '../components/findingLabels'
import { analyticsAPI, apiErrorMessage, editLogAPI, reviewsAPI, sessionsAPI, submissionsAPI } from '../services/api'
import { createPlayer, documentFor, formatTime, given, lastIndexAt, lineAt, linesOf, problemAt } from '../services/authorship'
import { loadSessionProblems } from '../services/problems'

const isHigh = (item) => ['high', 'critical'].includes(item.risk_level)
const needsDecision = (item) => !item.verdict && !['low', 'info'].includes(item.risk_level)
const VERDICTS = { concern: 'You marked it a concern', explained: 'You marked it explained' }

const Risk = ({ item }) => (isHigh(item) ? <span className="text-risk font-medium">high</span> : item.risk_level)

/** Signal details are JSON; findings are already sentences. */
function describe(item) {
  if (item.source !== 'signal') return item.detail && `${item.detail.replace(/\.$/, '')}.`
  return item.count > 1 ? `This happened ${item.count} times.` : 'This happened once.'
}

function Finding({ item, selected, onSelect }) {
  const facts = [item.t != null && formatTime(item.t), item.count > 1 && `${item.count} times`, item.source === 'similarity' && item.detail?.match(/^\d+% similar/)?.[0]].filter(Boolean).join(', ')
  return (
    <button type="button" onClick={onSelect} aria-pressed={selected}
      className={`block w-[264px] max-w-full -ml-3 px-3 pt-1.5 pb-2 rounded-lg text-left text-sm leading-[21px] hover:bg-hover ${selected ? 'bg-hover' : ''}`}>
      <span className="block font-medium">{labelFor(item.type)}</span>
      <span className="block text-muted">{facts}{facts && ', '}<Risk item={item} /></span>
      <span className={`block ${item.verdict ? 'text-muted' : ''}`}>{VERDICTS[item.verdict] ?? (needsDecision(item) ? 'Needs your decision' : 'For information')}</span>
    </button>
  )
}

/** The selected finding: what was seen, the pictures, and the interviewer's decision. */
function Inspector({ item, problem, sessionId, onDecide, onWatch }) {
  const [note, setNote] = useState(item.note ?? '')
  const [busy, setBusy] = useState(false)
  const decide = async (verdict) => {
    setBusy(true)
    await onDecide(item.key, verdict, note.trim() || null)
    setBusy(false)
  }
  return (
    <section aria-label="Selected finding">
      <h2 className="h2">{labelFor(item.type)}</h2>
      <p className="mt-1 text-base text-muted">{describe(item)}{problem && ` ${problem}, ${item.language}.`}</p>
      {item.evidence.length > 0 && (
        <>
          <div className="flex flex-wrap gap-2 mt-3.5">
            {item.evidence.map((e) => (
              <EvidencePhoto key={e.id} id={e.id} className="w-[calc(50%-4px)]"
                label={`${e.kind === 'screen' ? 'Screen' : 'Camera'}${e.elapsed_seconds != null ? `, ${formatTime(e.elapsed_seconds * 1000)}` : ''}`} />
            ))}
          </div>
          <p className="text-xs text-muted mt-1">Saved pictures are deleted after 30 days.</p>
        </>
      )}
      {onWatch && <button type="button" onClick={onWatch} className="link link-blue mt-1">Watch this moment</button>}
      {item.source === 'similarity' && <Link to={`/code-analysis?session=${sessionId}`} className="link link-blue mt-1">Compare the code</Link>}
      <label className="block mt-2.5 text-sm font-medium">
        Your note
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional" maxLength={2000} className="field mt-1.5 font-normal"
          onBlur={() => { if (item.verdict && note.trim() !== (item.note ?? '')) decide(item.verdict) }} />
      </label>
      <div className="flex gap-1.5 mt-2.5">
        {[['concern', 'Concern'], ['explained', 'Explained']].map(([value, text]) => (
          <button key={value} type="button" disabled={busy} aria-pressed={item.verdict === value} className="btn btn-soft"
            onClick={() => decide(item.verdict === value ? null : value)}>{text}</button>
        ))}
      </div>
      <p className="text-xs text-muted mt-2.5">Explained findings stop counting. These can all have honest explanations.</p>
    </section>
  )
}

function Identity({ identity, name, onDecide }) {
  if (!identity.asked && !identity.face) return null
  if (!identity.face && !identity.verdict) {
    return <p className="text-base text-muted">{name} didn’t take identity photos. You can check who they are on the call instead.</p>
  }
  return (
    <section className="flex flex-wrap gap-x-7 gap-y-4">
      <div className="flex gap-2">
        {identity.face && <EvidencePhoto id={identity.face} label={name} />}
        {identity.id_document
          ? <EvidencePhoto id={identity.id_document} label="ID photo" />
          : <div className="w-[178px] aspect-video bg-slot text-sm flex items-center justify-center">ID photo deleted</div>}
      </div>
      <div className="flex-1 min-w-[260px] -mt-1">
        <h2 className="h2">Is this the right person?</h2>
        <p className="text-sm text-muted mt-1 mb-3">Compare the photos yourself. The ID photo is deleted once you confirm a match.</p>
        <div className="flex gap-1.5">
          {[['match', 'Matches'], ['mismatch', 'Doesn’t match']].map(([value, text]) => (
            <button key={value} type="button" aria-pressed={identity.verdict === value} className="btn btn-soft"
              onClick={() => onDecide(identity.verdict === value ? null : value)}>{text}</button>
          ))}
        </div>
      </div>
    </section>
  )
}

function Answer({ answer, name }) {
  return (
    <div>
      <p className="text-lg font-semibold">{answer.question}</p>
      <p className="text-base mt-1 whitespace-pre-wrap">
        <span className="font-semibold">{name}</span> {answer.answer ?? <span className="text-muted">didn’t answer.</span>}
      </p>
      <p className="text-sm text-muted mt-1">
        A good answer: {answer.listen_for}{answer.seconds != null && ` Took ${answer.seconds} seconds.`}
        {answer.pasted && <span className="text-risk"> Includes pasted text.</span>}
      </p>
    </div>
  )
}

function Runs({ submissions, titleOf }) {
  return (
    <details className="group">
      <summary className="link cursor-pointer list-none">{submissions.length === 1 ? 'See the code run' : `See all ${submissions.length} code runs`}</summary>
      <ul className="mt-2">
        {submissions.map((s) => (
          <li key={s.id}>
            <details>
              <summary className="flex flex-wrap items-center gap-x-4 min-h-[44px] cursor-pointer text-base">
                <span className="font-medium">{titleOf(s.problem_id)}{s.is_final && ', final'}</span>
                <span className="text-muted">{s.language}, {new Date(s.submitted_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                <span className="ml-auto">{s.graded ? `${s.passed_cases} of ${s.total_cases} passed` : 'Not graded'}</span>
              </summary>
              <pre className="font-mono text-sm overflow-x-auto max-h-80 py-3 pl-4">{s.source_code.split('\n').map((l, i) => <div key={i}>{highlight(l, s.language)}{!l && ' '}</div>)}</pre>
            </details>
          </li>
        ))}
      </ul>
    </details>
  )
}

function Evaluation({ session, onSaved }) {
  const [score, setScore] = useState(session.final_score ?? '')
  const [notes, setNotes] = useState(session.notes || '')
  const [state, setState] = useState('')   // saving | saved | error
  const save = async (e) => {
    e.preventDefault()
    setState('saving')
    try {
      const value = score === '' ? null : Math.max(0, Math.min(100, Number(score)))
      const { data } = await sessionsAPI.update(session.id, { final_score: value, notes })
      onSaved(data)
      setScore(data.final_score ?? '')
      setState('saved')
      setTimeout(() => setState(''), 2000)
    } catch { setState('error') }
  }
  return (
    <form onSubmit={save}>
      <h2 className="h2">Your evaluation</h2>
      <label className="flex items-center gap-3 mt-3 text-base">
        <span className="flex-1">Final score</span>
        <input type="number" min={0} max={100} value={score} onChange={(e) => setScore(e.target.value)} className="field !w-20 text-right" />
        out of 100
      </label>
      <label className="block mt-2.5 text-base">
        Notes
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} placeholder="Strengths, concerns, recommendation" className="field mt-1.5 py-3" />
      </label>
      <button type="submit" disabled={state === 'saving'} className="btn btn-action mt-3 w-[150px]">
        {state === 'saving' ? 'Saving' : state === 'saved' ? 'Saved' : 'Save evaluation'}
      </button>
      {state === 'error' && <p role="alert" className="mt-2 text-sm text-risk">Your evaluation couldn’t be saved. Please try again.</p>}
    </form>
  )
}

export default function InterviewDetails() {
  const { id } = useParams()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [session, setSession] = useState(null)
  const [problems, setProblems] = useState([])
  const [submissions, setSubmissions] = useState([])
  const [scores, setScores] = useState(null)
  const [review, setReview] = useState(null)
  const [recording, setRecording] = useState(null)
  const [problemId, setProblemId] = useState(null)
  const [selected, setSelected] = useState(null)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    ;(async () => {
      try {
        const { data: sess } = await sessionsAPI.get(id)
        const [probs, subs, sc, rev, rec] = await Promise.all([
          loadSessionProblems(sess).catch(() => []),
          submissionsAPI.listForSession(id).then((r) => r.data).catch(() => []),
          analyticsAPI.score(id).then((r) => r.data).catch(() => null),
          reviewsAPI.get(id).then((r) => r.data).catch(() => null),
          editLogAPI.replay(id).then((r) => r.data).catch(() => null),
        ])
        if (cancelled) return
        setSession(sess)
        setProblems(probs)
        setSubmissions(subs)
        setScores(sc)
        setReview(rev)
        setRecording(rec)
        const first = rev?.items.find(needsDecision) ?? rev?.items[0]
        setSelected(first?.key ?? null)
        setProblemId(first?.problem_id ?? rec?.events.findLast((e) => e.p)?.p ?? probs[0]?.id ?? null)
      } catch (err) {
        if (!cancelled) setError(apiErrorMessage(err, 'Could not load this interview.'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [id])

  const replay = useReplay(recording)
  const player = useMemo(() => createPlayer(replay.events), [replay.events])
  const index = lastIndexAt(replay.events, replay.time)

  // At the end you read the problem you picked; while replaying you follow the candidate
  const view = useMemo(() => {
    const { shown } = player(index)
    if (!replay.atEnd && shown) return shown
    const last = replay.events.findLast((e) => e.p === String(problemId))
    if (last) return { problemId: String(problemId), language: last.l, doc: documentFor(replay.events, last.p, last.l) }
    const runs = submissions.filter((s) => s.problem_id === problemId)
    const run = runs.find((s) => s.is_final) ?? runs[runs.length - 1]
    return run ? { problemId, language: run.language, doc: given(run.source_code) } : null
  }, [player, index, replay.atEnd, replay.events, problemId, submissions])
  const lines = useMemo(() => (view ? linesOf(view.doc) : []), [view])

  if (loading) return <Loading />
  if (error) {
    return (
      <main className="sheet mx-4 sm:mx-6 mt-2 px-5 sm:px-[100px] py-10 min-h-[calc(100vh-4.5rem)]">
        <h1 className="h1">This interview couldn’t be loaded</h1>
        <p role="alert" className="mt-1.5 text-base text-risk">{error}</p>
        <Link to="/interviews" className="link">Back to interviews</Link>
      </main>
    )
  }

  const name = (session.candidate_name || 'The candidate').split(' ')[0]
  const titleOf = (pid) => problems.find((p) => String(p.id) === String(pid))?.title
  const items = review?.items ?? []
  const item = items.find((i) => i.key === selected)
  const undecided = items.filter(needsDecision).length
  const isOpen = !['completed', 'cancelled'].includes(session.status)
  // Signals aren't tied to a problem; show them with the one on screen at the time
  const homeOf = (i) => String(i.problem_id ?? (i.t != null && problemAt(replay.events, i.t)) ?? problems[0]?.id)
  const hasHome = (i) => problems.some((p) => String(p.id) === homeOf(i))
  const here = items.filter((i) => (hasHome(i) ? homeOf(i) : String(problems[0]?.id)) === String(view?.problemId ?? problemId))
  const waitingFor = (pid) => items.filter((i) => needsDecision(i) && homeOf(i) === String(pid)).length
  const runsHere = (recording?.runs ?? []).filter((r) => r.problem_id === String(view?.problemId) && r.t <= replay.time)

  const answers = replay.atEnd && view ? (review?.answers ?? []).flatMap((a, i) => {
    const quote = a.quote?.split('\n').find((l) => l.trim())?.trim()
    const line = quote ? lines.findIndex((l) => l.text.includes(quote)) : -1
    const elsewhere = quote && line < 0 && problems.some((p) => {
      const last = replay.events.findLast((e) => e.p === String(p.id))
      return last && documentFor(replay.events, last.p, last.l)?.text.includes(quote)
    })
    if (elsewhere || (line < 0 && String(view.problemId) !== String(problems[0]?.id))) return []
    return [{ id: `answer-${i}`, line: line < 0 ? lines.length - 1 : line, node: <Answer answer={a} name={name} /> }]
  }) : []

  const decide = async (key, verdict, note) => {
    setActionError('')
    try {
      const { data } = await reviewsAPI.decide(id, key, verdict, note)
      setReview(data)
      setScores((prev) => ({ ...prev, ...data.scores }))
    } catch (err) { setActionError(apiErrorMessage(err, 'Could not save your decision.')) }
  }
  const decideIdentity = async (verdict) => {
    setActionError('')
    try { setReview((await reviewsAPI.decideIdentity(id, verdict)).data) }
    catch (err) { setActionError(apiErrorMessage(err, 'Could not save your decision.')) }
  }
  const cancel = async () => {
    if (!window.confirm('Cancel this interview? The candidate’s access code will stop working.')) return
    try { setSession((await sessionsAPI.cancel(id)).data) }
    catch (err) { setActionError(apiErrorMessage(err, 'Could not cancel this interview.')) }
  }

  const status = isOpen ? { active: 'Live now.', waiting: 'In the waiting room.', scheduled: 'Not started yet.' }[session.status]
    : session.status === 'cancelled' ? 'Cancelled.'
    : review?.scores?.data_quality !== 'ok' ? 'Too little monitoring data arrived to score this. Look at it yourself before relying on it.'
    : undecided ? `${undecided} finding${undecided === 1 ? ' needs' : 's need'} your decision.`
    : items.length ? 'You have decided on every finding.' : 'The checks found nothing.'
  const percent = (v) => (v != null ? `${Math.round(v)}%` : 'No data')
  const solved = problems.filter((p) => submissions.some((s) => s.problem_id === p.id && s.is_accepted)).length

  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(300px,364px)] gap-6 px-4 sm:px-6 pt-2 max-w-[1680px]">
      <main className="sheet px-5 sm:pl-[22px] sm:pr-6 pt-10 pb-12 min-h-[calc(100vh-4.5rem)]">
        <div className="md:pl-[78px] mb-7">
          <div className="flex flex-wrap justify-between items-start gap-x-6 gap-y-2">
            <h1 className="h1">{session.candidate_name || 'Candidate'}</h1>
            {isOpen && (
              <div className="flex gap-1.5">
                <button type="button" onClick={cancel} className="btn btn-quiet">Cancel interview</button>
                <Link to={`/live-session?session=${id}`} className="btn btn-action">Open live session</Link>
              </div>
            )}
          </div>
          <p className="mt-1.5 text-base text-muted">
            {session.title}{session.candidate_role && `, ${session.candidate_role}`}. {new Date(session.started_at || session.scheduled_at || session.created_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}, {session.duration_minutes} minutes.{session.mode === 'unattended' && ' Taken without an interviewer.'}
          </p>
          <p aria-live="polite" className="text-base font-medium">{status}</p>
          {problems.length > 1 && (
            <div role="group" aria-label="Problem" className="flex flex-wrap gap-x-6 mt-2">
              {problems.map((p) => (
                <button key={p.id} type="button" className="seg" aria-pressed={String(view?.problemId ?? problemId) === String(p.id)}
                  onClick={() => { replay.seek(replay.duration); setProblemId(p.id) }}>
                  {p.title}{waitingFor(p.id) > 0 && `, ${waitingFor(p.id)} to decide`}
                </button>
              ))}
            </div>
          )}
        </div>

        {recording?.recorded && <div className="md:ml-[78px] mb-[34px]"><ReplayBar replay={replay} runs={recording.runs} /></div>}

        {lines.length || here.length ? (
          <MarkedCode lines={lines.length ? lines : linesOf(given(''))} language={view?.language}
            inserts={answers}
            notes={[
              ...here.map((i) => ({ id: i.key, line: lineAt(lines, i.t), node: <Finding item={i} selected={i.key === selected} onSelect={() => setSelected(i.key)} /> })),
              ...runsHere.slice(-3).map((r) => ({
                id: `run-${r.t}`, line: Math.max(0, lines.length - 1),
                node: <><p className="font-medium">{r.is_final ? 'Submitted this' : 'Ran the tests'}</p><p className="text-muted">{formatTime(r.t)}{r.total > 0 && `, ${r.passed} of ${r.total} passed`}</p></>,
              })),
            ]} />
        ) : <p className="md:ml-[78px] text-base text-muted">{isOpen ? 'The code will appear here once the interview starts.' : 'No code was written for this problem.'}</p>}
        {!recording?.recorded && !isOpen && <p className="md:ml-[78px] mt-6 text-sm text-muted">There is no recording of how this was written.</p>}

        <div className="md:ml-[78px] mt-12 space-y-8">
          {submissions.length > 0 && <Runs submissions={submissions} titleOf={(pid) => titleOf(pid) ?? 'Problem'} />}
          {review && !isOpen && <Identity identity={review.identity} name={name} onDecide={decideIdentity} />}
          {review && !isOpen && !review.consented && <p className="text-sm text-muted">{name} didn’t agree to photos being saved, so findings have no pictures. That isn’t a sign of anything.</p>}
        </div>
      </main>

      <aside aria-label="Review" className="ground pt-10 pb-12 space-y-11">
        {actionError && <p role="alert" className="text-base text-risk">{actionError}</p>}
        {isOpen && session.candidate_email && (
          <section>
            <h2 className="h2">Invite</h2>
            <p className="mt-1 mb-3 text-base text-muted break-words">{session.candidate_email}, access code <span className="font-mono">{session.access_token}</span></p>
            <InviteControls session={session} onSessionChange={setSession} />
          </section>
        )}
        {item && (
          <Inspector key={item.key} item={item} problem={item.problem_id && titleOf(item.problem_id)} sessionId={id} onDecide={decide}
            onWatch={recording?.recorded && item.t != null ? () => replay.playFrom(item.t - 3000) : null} />
        )}
        <Evaluation key={id} session={session} onSaved={setSession} />
        <section>
          <h2 className="h2">Scores</h2>
          <dl className="mt-2 text-base leading-8">
            {[
              ['Integrity', scores?.integrity_score != null ? `${Math.round(scores.integrity_score)} out of 100` : 'Not scored'],
              ['Engagement', percent(scores?.engagement_score)],
              ['Focus', percent(scores?.focus_score)],
              ['Problems solved', `${solved} of ${problems.length}`],
              ['Code runs', submissions.length],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4"><dt className="text-muted">{label}</dt><dd className="font-medium">{value}</dd></div>
            ))}
          </dl>
        </section>
      </aside>
    </div>
  )
}
