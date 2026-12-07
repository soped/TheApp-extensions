// Pure helpers for the shopping list widget (tested with node --test).

export const ITEMS = '/api/v3/shoppinglist/Items/'
export const DEALS = '/api/v3/shoppinglist/Deals/'

export function formatPrice(price, currency = 'DKK') {
  if (typeof price !== 'number' || !Number.isFinite(price)) return ''
  const amount = price.toFixed(2).replace('.', ',')
  return currency === 'DKK' ? `${amount} kr.` : `${amount} ${currency}`
}

export function formatDate(iso) {
  if (typeof iso !== 'string' || iso.length < 10) return ''
  const [year, month, day] = iso.slice(0, 10).split('-')
  return `${Number(day)}/${Number(month)}-${year}`
}

export function addRequest(name, quantity) {
  const cleanName = String(name || '').trim()
  if (!cleanName) return null
  const body = { action: 'add', name: cleanName }
  const cleanQuantity = String(quantity || '').trim()
  if (cleanQuantity) body.quantity = cleanQuantity
  return body
}

export const checkRequest = (id, checked) => ({ action: 'check', id, checked: Boolean(checked) })
export const removeRequest = id => ({ action: 'remove', id })
export const clearCheckedRequest = () => ({ action: 'clear_checked' })
export const clearAllRequest = () => ({ action: 'clear_all' })
export const undoClearAllRequest = token => ({ action: 'undo_clear_all', token })

// How long the "Undo" toast stays after a clear (the server keeps the undo for 10 minutes).
export const UNDO_SECONDS = 10

export function clearAllQuestion(count) {
  return `Remove all ${count} item${count === 1 ? '' : 's'} from the shopping list? Recipes, the weekly plan and the pantry stay.`
}

// Toast state after a clear, or null when there is nothing to undo.
export function undoToast(result, what) {
  if (!result || !result.undo || !result.undo.token) return null
  const count = result.removed ?? result.cleared ?? 0
  return { token: result.undo.token, message: `${what} (${count} item${count === 1 ? '' : 's'}).` }
}

// "Netto: 12,00 kr. (før 18,00 kr.) - Arla letmælk 1 L, until 13/12-2026"
export function describeDeal(best) {
  if (!best) return 'No current offer'
  const before = typeof best.pre_price === 'number' && best.pre_price > best.price
    ? ` (før ${formatPrice(best.pre_price, best.currency)})` : ''
  const quantity = best.quantity ? ` ${best.quantity}` : ''
  const until = best.valid_to ? `, until ${formatDate(best.valid_to)}` : ''
  return `${best.store_name}: ${formatPrice(best.price, best.currency)}${before} - ${best.product}${quantity}${until}`
}

// Which store has the best deal for most unchecked items, with their total.
export function storeSummary(items) {
  const stores = new Map()
  for (const item of items || []) {
    if (item.checked || !item.best) continue
    const entry = stores.get(item.best.store) || { store: item.best.store, name: item.best.store_name, count: 0, total: 0 }
    entry.count += 1
    entry.total = Math.round((entry.total + item.best.price) * 100) / 100
    stores.set(item.best.store, entry)
  }
  return [...stores.values()].sort((a, b) => b.count - a.count || a.total - b.total || a.name.localeCompare(b.name))
}

// "for Lasagne, Spaghetti bolognese"
export function recipesLine(recipes) {
  if (!recipes || !recipes.length) return ''
  return `for ${recipes.map(recipe => recipe.title).join(', ')}`
}

// Short sale badge: "Tilbud Netto 9,50 kr. til 12/12-2026"
export function saleBadge(item) {
  if (!item.best) return ''
  const until = item.best.valid_to ? ` til ${formatDate(item.best.valid_to)}` : ''
  return `Tilbud ${item.best.store_name} ${formatPrice(item.best.price, item.best.currency)}${until}`
}

export const CHANGED = 'shoppinglist:changed'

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

export function sourceProblems(stores) {
  return (stores || []).filter(store => store.status === 'error').map(store => `${store.name}: ${store.error}`)
}
