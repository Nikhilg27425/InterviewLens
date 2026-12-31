import React from 'react'

export function Eye({ width = 30 }) {
  return (
    <svg width={width} height={width * 0.6} viewBox="0 0 30 18" fill="none" aria-hidden="true" className="flex-shrink-0">
      <path d="M1.5 9S6.5 1.5 15 1.5 28.5 9 28.5 9 23.5 16.5 15 16.5 1.5 9 1.5 9Z" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
      <circle cx="15" cy="9" r="4" fill="currentColor" />
    </svg>
  )
}

const SIZES = { sm: [26, 'text-base'], md: [30, 'text-[19px]'], lg: [38, 'text-2xl'] }

export default function Logo({ size = 'md' }) {
  const [width, text] = SIZES[size] ?? SIZES.md
  return (
    <span className="inline-flex items-center gap-3.5 text-ink">
      <Eye width={width} />
      <span className={`font-bold tracking-[-0.012em] ${text}`}>InterviewLens</span>
    </span>
  )
}
