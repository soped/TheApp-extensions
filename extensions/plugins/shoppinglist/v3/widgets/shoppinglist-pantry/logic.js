// Pure helpers for the pantry widget.

export const PANTRY = '/api/v3/shoppinglist/Pantry/'
export const CHANGED = 'shoppinglist:changed'

export const addRequest = name => {
  const clean = String(name || '').trim()
  return clean ? { action: 'add', name: clean } : null
}
export const stillHaveRequest = id => ({ action: 'still_have', id })
export const goneRequest = id => ({ action: 'gone', id })

export function freshness(item) {
  if (item.status === 'uncertain') return 'maybe gone?'
  if (item.days_left <= 0) return 'use today'
  if (item.status === 'use_soon') return `use within ${item.days_left} day${item.days_left === 1 ? '' : 's'}`
  if (item.days_left > 60) return 'keeps for months'
  return `about ${item.days_left} days left`
}

// Pantry entries grouped by category, categories in a shop-friendly order.
const ORDER = ['kød', 'fisk', 'mejeri', 'grønt', 'frugt', 'brød', 'frost', 'kolonial', 'krydderi', 'andet']
export function byCategory(items) {
  const groups = new Map()
  for (const item of items || []) {
    if (item.status === 'uncertain') continue
    const key = ORDER.includes(item.category) ? item.category : 'andet'
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(item)
  }
  return ORDER.filter(key => groups.has(key)).map(key => ({ category: key, items: groups.get(key) }))
}

export function announce() {
  if (typeof globalThis.dispatchEvent === 'function' && typeof globalThis.CustomEvent === 'function') {
    globalThis.dispatchEvent(new globalThis.CustomEvent(CHANGED))
  }
}

export function listen(handler) {
  if (typeof globalThis.addEventListener !== 'function') return () => {}
  globalThis.addEventListener(CHANGED, handler)
  return () => globalThis.removeEventListener(CHANGED, handler)
}
