// Pure helpers for the "What's for dinner?" roulette widget (tested with node --test).

export const ROULETTE = '/api/v3/shoppinglist/Roulette/'
export const ITEMS = '/api/v3/shoppinglist/Items/'
export const PLAN = '/api/v3/shoppinglist/Plan/'
export const CHANGED = 'shoppinglist:changed'

export const MODES = [
  { id: 'random', label: 'Surprise me', hint: 'Any recipe from the catalogue and your own' },
  { id: 'have', label: 'Cook from what I have', hint: 'Uses what is on the list or at home' },
  { id: 'sale', label: 'On sale this week', hint: 'Ingredients on offer at Netto, Rema 1000, Føtex or Kvickly' },
]
export const FILTER_TAGS = ['hurtig', 'vegetar', 'børnevenlig']
export const PREP_LIMITS = [0, 20, 30, 45, 60]

export function spinPath({ mode = 'random', tags = [], maxPrep = 0, servings = 0, exclude = [], favourites = false } = {}) {
  const query = new URLSearchParams()
  query.set('mode', MODES.some(entry => entry.id === mode) ? mode : 'random')
  if (tags.length) query.set('tags', [...tags].sort().join(','))
  if (maxPrep > 0) query.set('max_prep', String(maxPrep))
  if (servings > 0) query.set('servings', String(servings))
  if (favourites) query.set('favourites', '1')
  if (exclude.length) query.set('exclude', exclude.join(','))
  return `${ROULETTE}?${query.toString()}`
}

export const keepRequest = recipeId => ({ action: 'keep', recipe_id: recipeId })
export const addMissingRequest = (recipeId, servings) => ({ action: 'add_recipes', recipes: [{ id: recipeId, servings }] })
export const addToPlanRequest = (recipeId, servings) => ({ action: 'add', recipe_id: recipeId, servings })

export function toggle(list, value) {
  return list.includes(value) ? list.filter(entry => entry !== value) : [...list, value]
}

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

// "Netto 30,00 kr. (før 45,00 kr.), until 12/12-2026"
export function offerLine(offer) {
  if (!offer) return ''
  const before = typeof offer.pre_price === 'number' && offer.pre_price > offer.price
    ? ` (før ${formatPrice(offer.pre_price, offer.currency)})` : ''
  const until = offer.valid_to ? `, until ${formatDate(offer.valid_to)}` : ''
  return `${offer.store_name} ${formatPrice(offer.price, offer.currency)}${before}${until}`
}

export function ingredientLine(item) {
  return item.quantity ? `${item.quantity} ${item.name}` : item.name
}

export function coverageText(result) {
  if (!result) return ''
  const { covered_count: covered, needed_count: needed } = result
  if (!needed) return 'Only pantry staples needed'
  return `${covered} of ${needed} ingredients on the list or at home`
}

export function savingText(result) {
  if (!result || !result.on_sale?.length) return ''
  const count = result.on_sale.length
  const saving = result.saving > 0 ? `, estimated saving ${formatPrice(result.saving)}` : ''
  return `${count} missing ingredient${count === 1 ? '' : 's'} on sale${saving}`
}

// While the wheel spins, show titles in turn; the real answer lands last.
export function spinFrames(titles, finalTitle, count = 8) {
  const pool = (titles || []).filter(title => title && title !== finalTitle)
  const frames = []
  for (let index = 0; index < count && pool.length; index += 1) frames.push(pool[(index * 7) % pool.length])
  if (finalTitle) frames.push(finalTitle)
  return frames
}

export function announce() {
  if (typeof globalThis.dispatchEvent === 'function' && typeof globalThis.CustomEvent === 'function') {
    globalThis.dispatchEvent(new globalThis.CustomEvent(CHANGED))
  }
}
