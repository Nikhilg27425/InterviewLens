/**
 * The single replacement that turns `before` into `after`:
 * at `pos`, remove `rm` characters and insert `ins`. Null when nothing changed.
 */
export function diffText(before, after) {
  if (before === after) return null
  const max = Math.min(before.length, after.length)
  let start = 0
  while (start < max && before[start] === after[start]) start++
  let end = 0
  while (end < max - start && before[before.length - 1 - end] === after[after.length - 1 - end]) end++

  // Never cut an emoji (surrogate pair) in half
  const isLow = (c) => c >= '\uDC00' && c <= '\uDFFF'
  if (start > 0 && (isLow(before[start] ?? '') || isLow(after[start] ?? ''))) start--
  if (end > 0 && isLow(before[before.length - end])) end--

  return { pos: start, rm: before.length - end - start, ins: after.slice(start, after.length - end) }
}

export function applyEdit(text, { pos = 0, rm = 0, ins = '' }) {
  return text.slice(0, pos) + ins + text.slice(pos + rm)
}
