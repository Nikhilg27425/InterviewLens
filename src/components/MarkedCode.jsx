/**
 * MarkedCode — code read like a marked-up page: when each part was written on the left,
 * what happened beside the lines it concerns on the right, pasted lines highlighted.
 */
import React, { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { formatTime } from '../services/authorship'

const LINE = 27
const NOTE_GAP = 14
const TIME_GAP_MS = 30000   // a line gets its own time after a pause this long

const WORDS = {
  Python: 'and|as|break|class|continue|def|elif|else|except|finally|for|from|if|import|in|is|lambda|not|or|pass|raise|return|try|while|with|yield',
  default: 'async|await|bool|boolean|break|case|catch|char|class|const|continue|do|double|else|extends|final|float|for|function|if|implements|import|int|interface|let|long|namespace|new|private|public|return|static|string|switch|template|this|throw|try|type|using|var|vector|void|while',
}
const PATTERNS = Object.fromEntries(Object.entries(WORDS).map(([language, words]) => [
  language, new RegExp(`("(?:[^"\\\\]|\\\\.)*"?|'(?:[^'\\\\]|\\\\.)*'?)|((?:${language === 'Python' ? '#' : '\\/\\/|^\\s*\\/?\\*'}).*)|\\b(${words})\\b`, 'g'),
]))

/** Bold keywords and quiet comments; nothing else needs colour. */
export function highlight(text, language) {
  const out = []
  let last = 0
  for (const m of text.matchAll(PATTERNS[language] ?? PATTERNS.default)) {
    if (m[1]) continue
    out.push(text.slice(last, m.index), <span key={m.index} className={m[2] ? 'text-muted' : 'font-semibold'}>{m[0]}</span>)
    last = m.index + m[0].length
  }
  return [...out, text.slice(last)]
}

function Line({ line, language }) {
  if (!line.outside || !line.text.trim()) return <div style={{ height: LINE }}>{highlight(line.text, language)}</div>
  const start = line.text.length - line.text.trimStart().length
  return (
    <div style={{ height: LINE }}>
      {line.text.slice(0, start)}
      <mark className="bg-mark text-ink py-[3px] px-[5px] -mx-[5px]">{highlight(line.text.slice(start).trimEnd(), language)}</mark>
    </div>
  )
}

function Segment({ lines, from, times, notes, language }) {
  const refs = useRef([])
  const [layout, setLayout] = useState({ tops: [], height: 0 })

  // Notes sit level with their line, or just below the note before
  useLayoutEffect(() => {
    let free = 0
    const tops = notes.map((n, i) => {
      const top = Math.max((n.line - from) * LINE - 3, free)
      free = top + (refs.current[i]?.offsetHeight ?? 0) + NOTE_GAP
      return top
    })
    const height = Math.max(0, free - NOTE_GAP)
    setLayout((prev) => (prev.height === height && prev.tops.length === tops.length && prev.tops.every((t, i) => t === tops[i]) ? prev : { tops, height }))
  })

  return (
    <div className="relative md:grid md:grid-cols-[78px_minmax(0,1fr)_268px]" style={{ '--notes': `${layout.height}px` }}>
      <div aria-hidden="true" className="hidden md:block text-right pr-[30px] text-xs text-muted select-none" style={{ lineHeight: `${LINE}px` }}>
        {lines.map((_, i) => <div key={i} style={{ height: LINE }}>{times[from + i] ?? ''}</div>)}
      </div>
      <pre className="overflow-x-auto scrollbar-thin font-mono text-base pl-[5px] -ml-[5px] pr-4" style={{ lineHeight: `${LINE}px` }}>
        {lines.map((line, i) => <Line key={i} line={line} language={language} />)}
      </pre>
      <div className="relative md:min-h-[var(--notes)]">
        {notes.map((n, i) => (
          <div key={n.id} ref={(el) => { refs.current[i] = el }} className="md:absolute md:left-0 w-[252px] max-w-full my-3 md:my-0 text-sm leading-[21px]" style={{ top: layout.tops[i] ?? 0 }}>
            {n.node}
          </div>
        ))}
      </div>
    </div>
  )
}

/**
 * lines   from linesOf()
 * notes   [{ id, line, node }]
 * inserts [{ id, line, node }] shown in full width under that line
 */
export default function MarkedCode({ lines, language, notes = [], inserts = [] }) {
  const times = useMemo(() => {
    let last = -Infinity
    return lines.map((l) => {
      if (l.t == null || !l.text.trim() || Math.abs(l.t - last) < TIME_GAP_MS) return null
      last = l.t
      return formatTime(l.t)
    })
  }, [lines])

  const cuts = [...new Set(inserts.map((x) => Math.min(x.line, lines.length - 1) + 1))].sort((a, b) => a - b)
  const edges = [0, ...cuts.filter((c) => c < lines.length), lines.length]
  const placed = notes.map((n) => ({ ...n, line: Math.min(Math.max(0, n.line), lines.length - 1) })).sort((a, b) => a.line - b.line)

  return edges.slice(0, -1).map((from, i) => {
    const to = edges[i + 1]
    return (
      <React.Fragment key={from}>
        <Segment lines={lines.slice(from, to)} from={from} times={times} language={language} notes={placed.filter((n) => n.line >= from && n.line < to)} />
        {inserts.filter((x) => Math.min(x.line, lines.length - 1) + 1 === to).map((x) => <div key={x.id} className="md:ml-[78px] max-w-[620px] mt-3.5 mb-5">{x.node}</div>)}
      </React.Fragment>
    )
  })
}
