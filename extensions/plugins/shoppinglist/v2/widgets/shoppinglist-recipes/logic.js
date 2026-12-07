// Pure helpers for the recipes widget: catalogue browsing, favourites and personal recipe forms.

export const RECIPES = '/api/v2/shoppinglist/Recipes/'
export const ITEMS = '/api/v2/shoppinglist/Items/'
export const PLAN = '/api/v2/shoppinglist/Plan/'
export const CHANGED = 'shoppinglist:changed'
export const UNITS = ['', 'g', 'kg', 'ml', 'dl', 'l', 'stk', 'spsk', 'tsk', 'pakke', 'dåse']
export const TAGS = ['hverdag', 'vegetar', 'børnevenlig', 'hurtig', 'fisk', 'gæster', 'billig', 'klassiker']

export function listPath({ q = '', tag = '', favourites = false, personal = false } = {}) {
  const query = new URLSearchParams()
  if (q.trim()) query.set('q', q.trim())
  if (tag) query.set('tags', tag)
  if (favourites) query.set('favourites', '1')
  if (personal) query.set('personal', '1')
  const text = query.toString()
  return text ? `${RECIPES}?${text}` : RECIPES
}

export function recipePath(id, servings) {
  const query = new URLSearchParams({ id })
  if (servings > 0) query.set('servings', String(servings))
  return `${RECIPES}?${query.toString()}`
}

export const favouriteRequest = (id, favourite) => ({ action: 'favourite', id, favourite: Boolean(favourite) })
export const deleteRequest = id => ({ action: 'delete', id })
export const parseRequest = text => ({ action: 'parse', text })
export const addToListRequest = (id, servings) => ({ action: 'add_recipes', recipes: [{ id, servings }] })
export const addToPlanRequest = (id, servings) => ({ action: 'add', recipe_id: id, servings })

function decimal(value) {
  return String(Math.round(value * 100) / 100).replace('.', ',')
}

// "1 kg hakket svinekød", "2 stk løg", "salt"
export function formatIngredient(item) {
  if (item.amount === null || item.amount === undefined) return item.name
  if (item.unit === 'g' && item.amount >= 1000) return `${decimal(item.amount / 1000)} kg ${item.name}`
  if (item.unit === 'ml' && item.amount >= 1000) return `${decimal(item.amount / 1000)} l ${item.name}`
  if (item.unit === 'ml' && item.amount >= 100) return `${decimal(item.amount / 100)} dl ${item.name}`
  return `${decimal(item.amount)} ${item.unit} ${item.name}`
}

export function emptyForm() {
  return { id: '', title: '', description: '', servings: 4, prep_minutes: '', tags: [], url: '',
    ingredients: [emptyIngredient()], steps: '' }
}

export function emptyIngredient() {
  return { amount: '', unit: '', name: '', category: '', pantry_staple: false }
}

// A recipe or a parsed draft -> editable form state (amounts as text so users can type "1,5").
export function toForm(recipe) {
  return {
    id: recipe.personal ? recipe.id : '',
    title: recipe.title || '',
    description: recipe.description || '',
    servings: recipe.base_servings || recipe.servings || 4,
    prep_minutes: recipe.prep_minutes ? String(recipe.prep_minutes) : '',
    tags: [...(recipe.tags || [])],
    url: recipe.url || '',
    ingredients: (recipe.ingredients || []).map(item => ({
      amount: item.amount === null || item.amount === undefined ? '' : String(item.amount).replace('.', ','),
      unit: item.unit || '', name: item.name || '', category: item.category || '', pantry_staple: Boolean(item.pantry_staple),
    })),
    steps: (recipe.steps || []).join('\n'),
  }
}

// Form state -> {body} for create/update, or {error} when the user must correct something.
export function fromForm(form) {
  const title = form.title.trim()
  if (!title) return { error: 'Give the recipe a title' }
  const ingredients = []
  for (const row of form.ingredients) {
    const name = row.name.trim()
    const amountText = String(row.amount).trim().replace(',', '.')
    if (!name && !amountText) continue
    if (!name) return { error: 'Every ingredient needs a name' }
    let amount = null
    if (amountText) {
      amount = Number(amountText)
      if (!Number.isFinite(amount) || amount <= 0) return { error: `Amount of ${name} must be a positive number` }
    }
    const ingredient = { name, amount, unit: amount === null ? '' : (row.unit || 'stk'), pantry_staple: Boolean(row.pantry_staple) }
    if (row.category) ingredient.category = row.category
    ingredients.push(ingredient)
  }
  if (!ingredients.length) return { error: 'Add at least one ingredient' }
  const servings = Number(form.servings)
  if (!Number.isInteger(servings) || servings < 1 || servings > 40) return { error: 'Servings must be 1 to 40' }
  let prep = null
  if (String(form.prep_minutes).trim()) {
    prep = Number(form.prep_minutes)
    if (!Number.isInteger(prep) || prep < 1 || prep > 1440) return { error: 'Time must be whole minutes' }
  }
  const body = {
    action: form.id ? 'update' : 'create', title, description: form.description.trim(), servings,
    prep_minutes: prep, tags: form.tags, ingredients,
    steps: form.steps.split('\n').map(step => step.trim()).filter(Boolean), url: form.url.trim(),
  }
  if (form.id) body.id = form.id
  return { body }
}

export function setRow(form, index, field, value) {
  const ingredients = form.ingredients.map((row, position) => position === index ? { ...row, [field]: value } : row)
  return { ...form, ingredients }
}

export function removeRow(form, index) {
  const ingredients = form.ingredients.filter((_, position) => position !== index)
  return { ...form, ingredients: ingredients.length ? ingredients : [emptyIngredient()] }
}

export function announce() {
  if (typeof globalThis.dispatchEvent === 'function' && typeof globalThis.CustomEvent === 'function') {
    globalThis.dispatchEvent(new globalThis.CustomEvent(CHANGED))
  }
}
