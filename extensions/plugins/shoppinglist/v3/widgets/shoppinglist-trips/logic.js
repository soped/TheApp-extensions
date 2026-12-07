// Pure helpers for the shopping trip planner widget.

export const TRIPS = '/api/v3/shoppinglist/Trips/'
export const CHANGED = 'shoppinglist:changed'

export function tripsPath({ week = '', threshold = '' } = {}) {
  const query = new URLSearchParams()
  if (week) query.set('week', week)
  const value = String(threshold).trim().replace(',', '.')
  if (value !== '' && Number.isFinite(Number(value))) query.set('threshold', value)
  const text = query.toString()
  return text ? `${TRIPS}?${text}` : TRIPS
}

export const clearTripsRequest = week => ({ action: 'clear', week })
export const undoClearTripsRequest = (week, token) => ({ action: 'undo_clear', week, token })
export const replanRequest = week => ({ action: 'replan', week })

// How long the "Undo" toast stays after a clear (the server keeps the undo for 10 minutes).
export const UNDO_SECONDS = 10

export const plannedItems = data => (data?.trips || []).reduce((sum, trip) => sum + trip.items, 0)

export function clearTripsQuestion(data) {
  const count = plannedItems(data)
  return `Remove the planned trips and store split for ${count} item${count === 1 ? '' : 's'}? The items stay on the shopping list.`
}

export function clearedNote(cleared) {
  if (!cleared || !cleared.items) return ''
  return `Trips cleared: ${cleared.items} item${cleared.items === 1 ? '' : 's'} on the list ${cleared.items === 1 ? 'has' : 'have'} no trip this week.`
}

export function announce() {
  if (typeof globalThis.dispatchEvent === 'function' && typeof globalThis.CustomEvent === 'function') {
    globalThis.dispatchEvent(new globalThis.CustomEvent(CHANGED))
  }
}

export function formatPrice(price) {
  if (typeof price !== 'number' || !Number.isFinite(price)) return ''
  return `${price.toFixed(2).replace('.', ',')} kr.`
}

export function shortDate(iso) {
  const [, month, day] = (iso || '').split('-')
  return month ? `${Number(day)}/${Number(month)}` : ''
}

// "2 stores: Netto + Føtex - 96,00 kr., save 42,00 kr. (+21,00 kr. vs 1 store)"
export function planLabel(plan) {
  const names = plan.stores.map(store => store.store_name).join(' + ')
  const count = `${plan.store_count} store${plan.store_count === 1 ? '' : 's'}`
  const extra = plan.store_count > 1 ? ` (+${formatPrice(plan.extra_saving)} vs ${plan.store_count - 1})` : ''
  return `${count}: ${names} - ${formatPrice(plan.total)}, save ${formatPrice(plan.saving)}${extra}`
}

export function itemLine(line) {
  const quantity = line.quantity ? ` (${line.quantity})` : ''
  const recipes = line.recipes?.length ? ` - for ${line.recipes.map(recipe => recipe.title).join(', ')}` : ''
  if (!line.offer) return `${line.name}${quantity}${recipes}`
  const until = line.offer.valid_to ? `, until ${shortDate(line.offer.valid_to.slice(0, 10))}` : ''
  return `${line.name}${quantity}: ${formatPrice(line.offer.price)} ${line.offer.product}${until}${recipes}`
}

export function tripTitle(trip) {
  const until = trip.covers_until && trip.covers_until !== trip.date ? ` (for dinners until ${shortDate(trip.covers_until)})` : ''
  return `Trip ${trip.trip}: ${trip.weekday} ${shortDate(trip.date)}${until} - ${trip.items} item${trip.items === 1 ? '' : 's'}`
}

export function listen(handler) {
  if (typeof globalThis.addEventListener !== 'function') return () => {}
  globalThis.addEventListener(CHANGED, handler)
  return () => globalThis.removeEventListener(CHANGED, handler)
}
