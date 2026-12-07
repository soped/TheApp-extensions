// Pure helpers for the weekly dinner plan widget.

export const PLAN = '/api/v3/shoppinglist/Plan/'
export const RECIPES = '/api/v3/shoppinglist/Recipes/'
export const CHANGED = 'shoppinglist:changed'

export const planPath = week => (week ? `${PLAN}?week=${encodeURIComponent(week)}` : PLAN)

// Monday of the week `offset` weeks after the given Monday (YYYY-MM-DD, calendar arithmetic in UTC).
export function shiftWeek(monday, offset) {
  const [year, month, day] = monday.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + offset * 7))
  return date.toISOString().slice(0, 10)
}

export const setRequest = (date, recipeId, servings) => ({ action: 'set', date, recipe_id: recipeId, servings })
export const servingsRequest = (date, servings) => ({ action: 'servings', date, servings })
export const clearRequest = date => ({ action: 'clear', date })
export const cookedRequest = date => ({ action: 'cooked', date })
export const autofillRequest = (week, servings) => (servings ? { action: 'autofill', week, servings } : { action: 'autofill', week })
export const generateRequest = week => ({ action: 'generate', week })

export function settingsRequest(settings) {
  return {
    action: 'settings', trips_per_week: Number(settings.trips_per_week),
    store_threshold: Number(String(settings.store_threshold).replace(',', '.')), default_servings: Number(settings.default_servings),
  }
}

export function shortDate(iso) {
  const [, month, day] = (iso || '').split('-')
  return month ? `${Number(day)}/${Number(month)}` : ''
}

export function generateSummary(result) {
  const parts = [`Added ${result.added.length} item${result.added.length === 1 ? '' : 's'} for ${result.dinners} dinner${result.dinners === 1 ? '' : 's'}`]
  if (result.already_on_list.length) parts.push(`${result.already_on_list.length} already on the list`)
  if (result.at_home.length) parts.push(`${result.at_home.length} at home`)
  if (result.staples.length) parts.push(`${result.staples.length} pantry staples skipped`)
  return parts.join(', ')
}

export function plannedCount(plan) {
  return (plan?.days || []).filter(day => day.recipe).length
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
