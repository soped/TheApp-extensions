import {
  RECIPES, ITEMS, PLAN, UNITS, TAGS, listPath, recipePath, favouriteRequest, deleteRequest, parseRequest,
  addToListRequest, addToPlanRequest, formatIngredient, emptyForm, emptyIngredient, toForm, fromForm, setRow, removeRow,
  announce,
} from './logic.js'

export default function ShoppingListRecipes({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [filters, setFilters] = useState({ q: '', tag: '', favourites: false, personal: false })
  const [list, setList] = useState(null)
  const [detail, setDetail] = useState(null)
  const [servings, setServings] = useState(0)
  const [form, setForm] = useState(null)
  const [paste, setPaste] = useState(null)
  const [unparsed, setUnparsed] = useState([])
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const fail = cause => { if (mounted.current) setError(cause.message) }
  const load = useCallback(() => api.request(listPath(filters)).then(result => {
    if (mounted.current) setList(result.recipes || [])
  }).catch(fail), [api, filters])

  useEffect(() => { load() }, [load])

  function open(id, portions) {
    setError('')
    setNotice('')
    return api.request(recipePath(id, portions)).then(result => {
      if (!mounted.current) return
      setDetail(result.recipe)
      setServings(result.recipe.servings)
      setForm(null)
      setPaste(null)
    }).catch(fail)
  }

  function send(path, body, message, after) {
    if (busy) return Promise.resolve()
    setBusy(true)
    setError('')
    setNotice('')
    return api.request(path, body).then(result => {
      if (!mounted.current) return
      if (message) setNotice(message(result))
      if (after) after(result)
    }).catch(fail).finally(() => { if (mounted.current) setBusy(false) })
  }

  function save(event) {
    event.preventDefault()
    const { body, error: problem } = fromForm(form)
    if (problem) return setError(problem)
    send(RECIPES, body, result => `Saved ${result.recipe.title}`, result => {
      setForm(null)
      setUnparsed([])
      load()
      open(result.recipe.id)
    })
  }

  function parse(event) {
    event.preventDefault()
    if (!paste.trim()) return
    send(RECIPES, parseRequest(paste), () => 'Check the parsed recipe, correct it and save', result => {
      setForm(toForm(result.draft))
      setUnparsed(result.draft.unparsed || [])
      setPaste(null)
    })
  }

  const field = (label, key, props = {}) => h('label', { style: { display: 'block', margin: '4px 0' } }, `${label} `,
    h(props.multiline ? 'textarea' : 'input', { value: form[key], style: { width: '100%' }, rows: props.rows,
      type: props.type || 'text', required: props.required, onChange: event => setForm({ ...form, [key]: event.target.value }) }))

  const editor = form && h('form', { onSubmit: save, 'aria-label': 'Recipe editor', style: { borderTop: '1px solid rgba(127,127,127,.35)', marginTop: 8, paddingTop: 8 } },
    h('h3', { style: { margin: '0 0 6px' } }, form.id ? 'Edit recipe' : 'New personal recipe'),
    unparsed.length > 0 && h('p', { style: { fontSize: '0.9em' } }, 'Lines not understood: ', unparsed.join(' · ')),
    field('Title', 'title', { required: true }),
    field('Description', 'description'),
    h('div', { style: { display: 'flex', gap: 8 } }, field('Servings', 'servings', { type: 'number' }), field('Minutes', 'prep_minutes', { type: 'number' })),
    h('fieldset', null, h('legend', null, 'Tags'), TAGS.map(tag => h('label', { key: tag, style: { marginRight: 8 } },
      h('input', { type: 'checkbox', checked: form.tags.includes(tag),
        onChange: () => setForm({ ...form, tags: form.tags.includes(tag) ? form.tags.filter(t => t !== tag) : [...form.tags, tag] }) }), ` ${tag}`))),
    h('fieldset', null, h('legend', null, 'Ingredients'),
      form.ingredients.map((row, index) => h('div', { key: index, style: { display: 'flex', gap: 4, marginBottom: 4, flexWrap: 'wrap' } },
        h('input', { 'aria-label': 'Amount', value: row.amount, style: { width: 60 }, onChange: event => setForm(setRow(form, index, 'amount', event.target.value)) }),
        h('select', { 'aria-label': 'Unit', value: row.unit, onChange: event => setForm(setRow(form, index, 'unit', event.target.value)) },
          UNITS.map(unit => h('option', { key: unit, value: unit }, unit || '–'))),
        h('input', { 'aria-label': 'Ingredient', value: row.name, placeholder: 'hakket svinekød', style: { flex: 1, minWidth: 120 },
          onChange: event => setForm(setRow(form, index, 'name', event.target.value)) }),
        h('label', { title: 'Pantry staple: not added to shopping lists' },
          h('input', { type: 'checkbox', checked: row.pantry_staple, onChange: event => setForm(setRow(form, index, 'pantry_staple', event.target.checked)) }), ' staple'),
        h('button', { type: 'button', className: 'secondary', 'aria-label': `Remove ingredient ${index + 1}`, onClick: () => setForm(removeRow(form, index)) }, '×'))),
      h('button', { type: 'button', className: 'secondary', onClick: () => setForm({ ...form, ingredients: [...form.ingredients, emptyIngredient()] }) }, 'Add ingredient')),
    field('Steps (one per line)', 'steps', { multiline: true, rows: 5 }),
    h('div', { style: { display: 'flex', gap: 6 } },
      h('button', { type: 'submit', disabled: busy }, 'Save recipe'),
      h('button', { type: 'button', className: 'secondary', onClick: () => { setForm(null); setUnparsed([]) } }, 'Cancel')))

  const pasteBox = paste !== null && h('form', { onSubmit: parse, style: { marginTop: 8 } },
    h('label', null, 'Paste a recipe as plain text ',
      h('textarea', { value: paste, rows: 8, style: { width: '100%' }, placeholder: 'Titel\n4 personer\nIngredienser:\n500 g hakket svinekød\n…\nFremgangsmåde:\n…',
        onChange: event => setPaste(event.target.value) })),
    h('div', { style: { display: 'flex', gap: 6 } },
      h('button', { type: 'submit', disabled: busy || !paste.trim() }, 'Read ingredients'),
      h('button', { type: 'button', className: 'secondary', onClick: () => setPaste(null) }, 'Cancel')))

  const view = detail && !form && h('article', { style: { borderTop: '1px solid rgba(127,127,127,.35)', marginTop: 8, paddingTop: 8 } },
    h('h3', { style: { margin: '0 0 4px' } }, detail.title, detail.personal ? ' (mine)' : ''),
    h('div', { style: { fontSize: '0.9em', opacity: 0.85 } }, [detail.prep_minutes ? `${detail.prep_minutes} min` : '', ...detail.tags].filter(Boolean).join(' · ')),
    detail.description && h('p', null, detail.description),
    h('label', null, 'Servings ', h('input', { type: 'number', min: 1, max: 40, value: servings, style: { width: 60 },
      onChange: event => { const value = Number(event.target.value); setServings(value); if (value >= 1 && value <= 40) open(detail.id, value) } })),
    h('ul', null, detail.ingredients.map((item, index) => h('li', { key: index, style: { opacity: item.pantry_staple ? 0.65 : 1 } },
      formatIngredient(item), item.pantry_staple ? ' (staple)' : ''))),
    detail.steps.length > 0 && h('ol', null, detail.steps.map((step, index) => h('li', { key: index }, step))),
    h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 6 } },
      h('button', { type: 'button', disabled: busy, onClick: () => send(ITEMS, addToListRequest(detail.id, detail.servings),
        result => `Added ${result.added.length} item(s); ${result.already_on_list.length} already on the list, ${result.at_home.length} at home`, announce) }, 'Add ingredients to list'),
      h('button', { type: 'button', disabled: busy, onClick: () => send(PLAN, addToPlanRequest(detail.id, detail.servings),
        result => `Planned for ${result.date}`, announce) }, 'Add to weekly plan'),
      h('button', { type: 'button', className: 'secondary', disabled: busy, onClick: () => send(RECIPES, favouriteRequest(detail.id, !detail.favourite),
        null, result => { setDetail({ ...detail, favourite: result.favourite }); load() }) }, detail.favourite ? '★ Favourite' : '☆ Favourite'),
      detail.personal && h('button', { type: 'button', className: 'secondary', disabled: busy,
        onClick: () => api.request(recipePath(detail.id)).then(result => { if (mounted.current) setForm(toForm(result.recipe)) }).catch(fail) }, 'Edit'),
      detail.personal && h('button', { type: 'button', className: 'danger', disabled: busy,
        onClick: () => send(RECIPES, deleteRequest(detail.id), () => `Deleted ${detail.title}`, () => { setDetail(null); load() }) }, 'Delete')))

  return h('section', { className: 'shoppinglist-recipes', 'aria-label': config?.title || 'Recipes' },
    h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' } },
      h('input', { type: 'search', 'aria-label': 'Search recipes', placeholder: 'Search: frikadeller, kylling…', value: filters.q,
        onChange: event => setFilters({ ...filters, q: event.target.value }), style: { flex: '1 1 160px' } }),
      h('select', { 'aria-label': 'Tag', value: filters.tag, onChange: event => setFilters({ ...filters, tag: event.target.value }) },
        h('option', { value: '' }, 'All tags'), TAGS.map(tag => h('option', { key: tag, value: tag }, tag))),
      h('label', null, h('input', { type: 'checkbox', checked: filters.favourites, onChange: () => setFilters({ ...filters, favourites: !filters.favourites }) }), ' favourites'),
      h('label', null, h('input', { type: 'checkbox', checked: filters.personal, onChange: () => setFilters({ ...filters, personal: !filters.personal }) }), ' mine'),
      h('button', { type: 'button', className: 'secondary', onClick: () => { setForm(emptyForm()); setPaste(null); setUnparsed([]) } }, 'New recipe'),
      h('button', { type: 'button', className: 'secondary', onClick: () => { setPaste(''); setForm(null) } }, 'Paste recipe')),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    notice && h('p', { role: 'status' }, notice),
    list === null && !error && h('p', null, 'Loading recipes…'),
    list && list.length === 0 && h('p', null, 'No recipes match.'),
    list && list.length > 0 && h('ul', { style: { listStyle: 'none', padding: 0, margin: '8px 0', maxHeight: 260, overflowY: 'auto' } },
      list.map(recipe => h('li', { key: recipe.id, style: { padding: '3px 0' } },
        h('button', { type: 'button', className: 'link', style: { background: 'none', border: 0, padding: 0, color: 'inherit', textDecoration: 'underline', cursor: 'pointer' },
          onClick: () => open(recipe.id) }, `${recipe.favourite ? '★ ' : ''}${recipe.title}`),
        h('span', { style: { fontSize: '0.85em', opacity: 0.75 } }, ` · ${recipe.prep_minutes ? `${recipe.prep_minutes} min` : ''}${recipe.personal ? ' · mine' : ''}`)))),
    pasteBox, editor, view)
}
