import React, { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import Loading from '../components/Loading'
import { INTERVIEW_CREATED } from '../components/AppLayout'
import { labelFor } from '../components/findingLabels'
import { analyticsAPI, sessionsAPI, signalsAPI } from '../services/api'
import { useSubscription } from '../contexts/SubscriptionContext'

const FILTERS = ['All', 'Live', 'Risk alerts']
const FINISHED_SHOWN = 5
const REFRESH_MS = 20000

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`
const time = (d) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
const firstName = (s) => (s.candidate_name || 'The candidate').split(' ')[0]

function when(s) {
  const at = s.started_at || s.scheduled_at || s.created_at
  if (!at) return ''
  const d = new Date(at)
  return d.toDateString() === new Date().toDateString() ? time(d) : d.toLocaleDateString([], { month: 'short', day: 'numeric' })
}

function timeLeft(s) {
  if (!s.started_at) return null
  const left = Math.max(0, Math.round(s.duration_minutes * 60 - (Date.now() - new Date(s.started_at)) / 1000))
  return `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')} left`
}

const High = ({ children }) => <span className="text-risk font-medium">{children}</span>

/** What the right-hand margin says about an interview: [first line, second line]. */
function remarks(s, risk, latest) {
  if (s.status === 'active') {
    const high = ['high', 'critical'].includes(latest?.risk_level)
    return [
      latest
        ? <span className={high ? 'bg-mark py-[3px] px-[5px] -mx-[5px]' : ''}>{labelFor(latest.signal_type)}</span>
        : 'Nothing flagged',
      <>{timeLeft(s)}{latest && <>, {high ? <High>high</High> : latest.risk_level}</>}</>,
    ]
  }
  if (s.status === 'waiting') return ['In the waiting room', '']
  if (s.status === 'scheduled') {
    return [s.scheduled_at ? 'Scheduled' : 'Not started', s.scheduled_at ? time(new Date(s.scheduled_at)) : '']
  }
  if (s.status === 'cancelled') return ['Cancelled', '']
  const medium = risk.medium ? `${risk.medium} medium` : ''
  if (risk.high) return [<High>{risk.high} high</High>, medium]
  return [medium || (risk.needs_review ? 'Needs a look' : 'Nothing flagged'), s.final_score != null ? `Score ${s.final_score}` : '']
}

function Row({ session: s, risk, latest, review }) {
  const [first, second] = remarks(s, risk, latest)
  const open = ['active', 'waiting', 'scheduled'].includes(s.status)
  const name = s.candidate_name || 'Candidate'
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] sm:grid-cols-[78px_minmax(0,1fr)_minmax(0,220px)_132px] gap-x-0 py-2.5 items-start">
      <span className="hidden sm:block text-right pr-[30px] text-xs leading-6 text-muted whitespace-nowrap">{when(s)}</span>
      <div className="min-w-0 pr-4">
        <p className="text-[17px] leading-6 font-semibold truncate">{name}</p>
        <p className="text-sm text-muted truncate">{s.title}</p>
        <p className="sm:hidden text-sm mt-1">{first}{second && <span className="text-muted"> {second}</span>}</p>
      </div>
      <div className="hidden sm:block text-sm min-w-0">
        <p className="font-medium">{first}</p>
        <p className="text-muted">{second}</p>
      </div>
      <div className="text-right">
        {s.status === 'active'
          ? <Link to={`/live-session?session=${s.id}`} className="btn btn-action">Join session</Link>
          : (
            <Link to={open ? `/live-session?session=${s.id}` : `/interviews/${s.id}`} aria-label={`${review ? 'Review' : open ? 'Open' : 'View'}: ${name}`}
              className={`link ${review || s.status === 'waiting' ? 'link-blue' : ''}`}>
              {review ? 'Review' : open ? 'Open' : 'View'}
            </Link>
          )}
      </div>
    </li>
  )
}

function Week({ sessions }) {
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => {
    const day = new Date()
    day.setHours(0, 0, 0, 0)
    day.setDate(day.getDate() - (6 - i))
    const made = sessions.filter((s) => new Date(s.created_at).toDateString() === day.toDateString())
    return {
      label: i === 6 ? 'Today' : day.toLocaleDateString([], { weekday: 'short' }),
      total: made.length,
      done: made.filter((s) => s.status === 'completed').length,
    }
  }), [sessions])
  const total = days.reduce((n, d) => n + d.total, 0)
  const done = days.reduce((n, d) => n + d.done, 0)
  const most = Math.max(1, ...days.map((d) => d.total))
  // One block per interview, thinner on a busy week
  const block = Math.max(3, Math.min(20, 116 / most - 4))
  return (
    <section>
      <h2 className="h2">This week</h2>
      <p className="flex gap-5 mt-1.5 text-sm text-muted">
        <span className="inline-flex items-center gap-2"><span className="w-3.5 h-3.5 bg-ink" />{done} completed</span>
        <span className="inline-flex items-center gap-2"><span className="w-3.5 h-3.5 border-2 border-muted" />{total - done} not completed</span>
      </p>
      <div className="flex gap-2 h-[145px] mt-5" role="img"
        aria-label={`Interviews created each day: ${days.map((d) => `${d.label} ${d.total}`).join(', ')}. ${done} of ${total} are completed.`}>
        {days.map((d, i) => (
          <div key={d.label} className="flex-1 flex flex-col justify-end" style={{ gap: Math.min(4, block / 2) }}>
            {Array.from({ length: d.total }, (_, n) => (
              <span key={n} style={{ height: block }} className={d.total - n <= d.done ? 'bg-ink' : 'border-2 border-muted'} />
            ))}
            <span className={`mt-1 text-center text-xs ${i === 6 ? 'font-semibold' : 'text-muted'}`}>{d.label}</span>
          </div>
        ))}
      </div>
    </section>
  )
}

function Plan() {
  const { percentUsed, isUnlimited, isExpired, used, limit, loading } = useSubscription()
  if (loading) return null
  const blocked = !isUnlimited && (percentUsed >= 100 || isExpired)
  return (
    <section className="mt-12">
      <h2 className="h2">Your plan</h2>
      <p className={`mt-2 text-base ${blocked ? 'text-risk' : 'text-muted'}`}>
        {isExpired ? 'Your plan has expired. Renew it to create new interviews.'
          : isUnlimited ? 'Unlimited interviews.'
          : blocked ? `You have used all ${limit} interviews.`
          : `${used} of ${plural(limit, 'interview')} used.`}
      </p>
      {blocked
        ? <button type="button" className="btn btn-action mt-3" onClick={() => window.dispatchEvent(new CustomEvent('openUpgradeModal'))}>{isExpired ? 'Renew plan' : 'Upgrade'}</button>
        : <Link to="/billing" className="link">See billing</Link>}
    </section>
  )
}

export default function Dashboard() {
  const [reloadKey, setReloadKey] = useState(0)
  const [filter, setFilter] = useState('All')
  const [sessions, setSessions] = useState([])
  const [overview, setOverview] = useState(null)
  const [latest, setLatest] = useState({})   // session id -> newest signal, for running interviews
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const load = () => Promise.all([sessionsAPI.list(), analyticsAPI.overview()])
      .then(async ([{ data: list }, { data: ov }]) => {
        const running = list.filter((s) => s.status === 'active')
        const signals = await Promise.all(running.map((s) =>
          signalsAPI.forSession(s.id).then(({ data }) => [s.id, data[data.length - 1]]).catch(() => [s.id, null])))
        if (cancelled) return
        setSessions(list)
        setOverview(ov)
        setLatest(Object.fromEntries(signals))
        setError('')
      })
      .catch(() => { if (!cancelled) setError('Could not load your interviews. Check your connection and try again.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    load()
    const timer = setInterval(() => { if (!document.hidden) load() }, REFRESH_MS)
    return () => { cancelled = true; clearInterval(timer) }
  }, [reloadKey])

  useEffect(() => {
    const reload = () => setReloadKey((k) => k + 1)
    window.addEventListener(INTERVIEW_CREATED, reload)
    return () => window.removeEventListener(INTERVIEW_CREATED, reload)
  }, [])

  const riskFor = (id) => overview?.per_session?.[id] || { high: 0, medium: 0, low: 0 }
  const by = (key) => (a, b) => new Date(b[key] || b.created_at) - new Date(a[key] || a.created_at)

  const live = sessions.filter((s) => s.status === 'active')
  const waiting = sessions.filter((s) => s.status === 'waiting')
  const completed = sessions.filter((s) => s.status === 'completed')
  const review = completed.filter((s) => riskFor(s.id).needs_review).sort(by('ended_at'))
  const groups = [
    { title: 'Now', rows: [...live, ...waiting] },
    { title: 'To review', rows: review, review: true },
    { title: 'Coming up', rows: sessions.filter((s) => s.status === 'scheduled').sort((a, b) => new Date(a.scheduled_at || a.created_at) - new Date(b.scheduled_at || b.created_at)) },
    { title: 'Finished', rows: completed.filter((s) => !riskFor(s.id).needs_review).sort(by('ended_at')).slice(0, FINISHED_SHOWN) },
  ].map((g) => ({
    ...g,
    rows: g.rows.filter((s) =>
      filter === 'All' || (filter === 'Live' ? ['active', 'waiting'].includes(s.status) : riskFor(s.id).needs_review)),
  })).filter((g) => g.rows.length)

  const now = live.length + waiting.length
  const summary = [
    live.length === 1 ? `${firstName(live[0])} is live` : live.length > 1 && `${live.length} are live`,
    waiting.length === 1 ? `${firstName(waiting[0])} is waiting` : waiting.length > 1 && `${waiting.length} are waiting`,
  ].filter(Boolean).join(' and ')

  if (loading) return <Loading />

  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(280px,364px)] gap-6 px-4 sm:px-6 pt-2 max-w-[1680px]">
      <main className="sheet px-5 sm:pl-[22px] sm:pr-10 pt-10 pb-12 min-h-[calc(100vh-4.5rem)]">
        <div className="sm:pl-[78px] flex flex-wrap justify-between gap-x-8 gap-y-2 mb-9">
          <div>
            <h1 className="h1">
              {now ? `${plural(now, 'interview')} ${now === 1 ? 'needs' : 'need'} you now` : review.length ? `${plural(review.length, 'interview')} to review` : 'Nothing needs you now'}
            </h1>
            <p className="mt-1.5 text-base text-muted">
              {[summary && `${summary}.`, now > 0 && review.length > 0 && `${plural(review.length, 'finished interview')} ${review.length === 1 ? 'needs' : 'need'} a review.`].filter(Boolean).join(' ')}
            </p>
          </div>
          <div role="group" aria-label="Show" className="flex gap-[22px] -mt-1">
            {FILTERS.map((f) => <button key={f} type="button" className="seg" aria-pressed={filter === f} onClick={() => setFilter(f)}>{f}</button>)}
          </div>
        </div>

        {error && <p role="alert" className="sm:ml-[78px] mb-6 text-base text-risk">{error} <button type="button" className="link ml-2" onClick={() => setReloadKey((k) => k + 1)}>Try again</button></p>}

        {groups.map((g) => (
          <section key={g.title} className="mb-7">
            <h2 className="h2 sm:ml-[78px] mb-1">{g.title}</h2>
            <ul>{g.rows.map((s) => <Row key={s.id} session={s} risk={riskFor(s.id)} latest={latest[s.id]} review={g.review} />)}</ul>
          </section>
        ))}
        {!groups.length && !error && (
          <p className="sm:ml-[78px] text-base text-muted">
            {!sessions.length ? 'You have no interviews yet. Create one with “New interview”.'
              : filter === 'Live' ? 'No interview is running.' : filter === 'All' ? 'Nothing here.' : 'Nothing has been flagged.'}
          </p>
        )}
        {filter === 'All' && sessions.length > 0 && (
          <Link to="/interviews" className="link sm:ml-[78px]">See {sessions.length === 1 ? 'your interview' : `all ${sessions.length} interviews`}</Link>
        )}
      </main>

      <aside aria-label="Your numbers" className="ground pt-10 pb-12">
        <Week sessions={sessions} />
        <section className="mt-12">
          <h2 className="h2">All interviews</h2>
          <dl className="mt-2 text-base leading-8">
            {[
              ['Interviews', sessions.length],
              ['Completed', completed.length],
              ['Average score', overview?.avg_score != null ? `${overview.avg_score} out of 100` : 'None yet'],
              ['Passed', overview?.pass_rate != null ? `${overview.pass_rate}%` : 'None yet'],
              ['High-risk signals', overview?.high_risk_signals ? `${overview.high_risk_signals} in ${plural(overview.flagged_sessions, 'interview')}` : 'None'],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4"><dt className="text-muted">{label}</dt><dd className="font-medium">{value}</dd></div>
            ))}
          </dl>
        </section>
        <Plan />
      </aside>
    </div>
  )
}
