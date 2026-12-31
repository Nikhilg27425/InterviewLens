import React from 'react'

export default function Loading({ children = 'Loading' }) {
  return <p role="status" className="flex items-center justify-center h-64 text-base text-muted">{children}</p>
}
