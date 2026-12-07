import {
  MODES, FILTER_TAGS, PREP_LIMITS, ITEMS, PLAN, ROULETTE, spinPath, keepRequest, addMissingRequest, addToPlanRequest,
  toggle, offerLine, ingredientLine, coverageText, savingText, spinFrames, announce,
} from './logic.js'

const RECIPES = '/api/v2/shoppinglist/Recipes/'

export default function ShoppingListRoulette({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef } = React
  const [mode, setMode] = useState(config?.mode || 'random')
  const [tags, setTags] = useState([])
  const [maxPrep, setMaxPrep] = useState(0)
  const [servings, setServings] = useState(0)
  const [favourites, setFavourites] = useState(false)
  const [shown, setShown] = useState([])
  const [titles, setTitles] = useState([])
  const [data, setData] = useState(null)
  const [display, setDisplay] = useState('')
  const [spinning, setSpinning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const mounted = useRef(true)
  const timer = useRef(null)

  useEffect(() => {
    mounted.current = true
    api.request(RECIPES).then(result => {
      if (mounted.current) setTitles((result.recipes || []).map(recipe => recipe.title))
    }).catch(() => {})
    return () => { mounted.current = false; if (timer.current) clearInterval(timer.current) }
  }, [api])

  function spin(reroll) {
    if (spinning) return
    const exclude = reroll && data?.result ? [...shown, data.result.recipe.id] : []
    setSpinning(true)
    setError('')
    setNotice('')
    const started = Date.now()
    api.request(spinPath({ mode, tags, maxPrep, servings, exclude, favourites })).then(result => {
      if (!mounted.current) return
      const frames = spinFrames(titles, result.result?.recipe?.title)
      let index = 0
      timer.current = setInterval(() => {
        if (!mounted.current) return clearInterval(timer.current)
        setDisplay(frames[index] || '')
        index += 1
        if (index >= frames.length && Date.now() - started > 600) {
          clearInterval(timer.current)
          setData(result)
          setShown(exclude)
          if (!servings && result.servings) setServings(result.servings)
          setSpinning(false)
        }
      }, 90)
    }).catch(cause => {
      if (mounted.current) { setError(cause.message); setSpinning(false) }
    })
  }

  function act(path, body, message) {
    if (busy || !data?.result) return
    setBusy(true)
    setError('')
    api.request(path, body).then(result => {
      if (!mounted.current) return
      setNotice(message(result))
      announce()
    }).catch(cause => { if (mounted.current) setError(cause.message) })
      .finally(() => { if (mounted.current) setBusy(false) })
  }

  const result = data?.result
  const recipe = result?.recipe
  const filterChange = fn => value => { fn(value); setShown([]) }

  return h('section', { className: 'shoppinglist-roulette', 'aria-label': config?.title || "What's for dinner?" },
    h('div', { role: 'radiogroup', 'aria-label': 'Mode', style: { display: 'flex', flexWrap: 'wrap', gap: 6 } },
      MODES.map(entry => h('button', {
        key: entry.id, type: 'button', role: 'radio', 'aria-checked': mode === entry.id, title: entry.hint,
        className: mode === entry.id ? '' : 'secondary', onClick: () => filterChange(setMode)(entry.id),
      }, entry.label))),
    h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 10, margin: '8px 0', alignItems: 'center' } },
      FILTER_TAGS.map(tag => h('label', { key: tag },
        h('input', { type: 'checkbox', checked: tags.includes(tag), onChange: () => filterChange(setTags)(toggle(tags, tag)) }), ` ${tag}`)),
      h('label', null, 'Max time ',
        h('select', { value: maxPrep, onChange: event => filterChange(setMaxPrep)(Number(event.target.value)) },
          PREP_LIMITS.map(limit => h('option', { key: limit, value: limit }, limit ? `${limit} min` : 'any')))),
      h('label', null, 'Servings ',
        h('input', { type: 'number', min: 1, max: 40, value: servings || '', placeholder: '4', style: { width: 56 },
          onChange: event => setServings(Number(event.target.value) || 0) })),
      h('label', null, h('input', { type: 'checkbox', checked: favourites, onChange: () => filterChange(setFavourites)(!favourites) }), ' favourites only')),
    h('div', { style: { display: 'flex', gap: 6, alignItems: 'center' } },
      h('button', { type: 'button', disabled: spinning, onClick: () => spin(false) }, spinning ? 'Spinning…' : '🎡 Spin'),
      result && h('button', { type: 'button', className: 'secondary', disabled: spinning, onClick: () => spin(true) }, 'Reroll')),
    spinning && h('p', { 'aria-live': 'polite', style: { fontSize: '1.3em', fontWeight: 700 } }, display || '…'),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    !spinning && data && !result && h('p', null, data.message || 'No recipe found'),
    !spinning && recipe && h('article', { style: { marginTop: 10, border: '1px solid rgba(127,127,127,.35)', borderRadius: 8, padding: 10 } },
      h('h3', { style: { margin: '0 0 4px' } }, recipe.title),
      h('div', { style: { fontSize: '0.9em', opacity: 0.85 } },
        [recipe.prep_minutes ? `${recipe.prep_minutes} min` : '', `${recipe.servings} servings`, ...(recipe.tags || [])].filter(Boolean).join(' · '),
        data.used_recent ? ' · (made recently - every other option was shown)' : ''),
      recipe.description && h('p', { style: { margin: '6px 0' } }, recipe.description),
      h('p', { style: { margin: '6px 0', fontWeight: 600 } }, coverageText(result)),
      result.covered.length > 0 && h('div', null, h('strong', null, 'Have: '),
        result.covered.map(item => `${item.name} (${item.where === 'home' ? 'at home' : 'on list'})`).join(', ')),
      result.missing.length > 0 && h('div', null, h('strong', null, 'Missing:'),
        h('ul', { style: { margin: '4px 0', paddingLeft: 18 } }, result.missing.map(item => h('li', { key: item.name },
          ingredientLine(item),
          item.offer && h('span', { style: { marginLeft: 6, background: '#2e7d32', color: '#fff', borderRadius: 4, padding: '0 5px', fontSize: '0.85em' } },
            `Tilbud: ${offerLine(item.offer)}`))))),
      savingText(result) && h('p', { style: { margin: '4px 0' } }, savingText(result)),
      h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 } },
        h('button', { type: 'button', disabled: busy, onClick: () => act(ROULETTE, keepRequest(recipe.id), () => `Kept ${recipe.title}`) }, 'Keep'),
        h('button', { type: 'button', disabled: busy || result.missing.length === 0,
          onClick: () => act(ITEMS, addMissingRequest(recipe.id, recipe.servings),
            response => `Added ${response.added.length} item${response.added.length === 1 ? '' : 's'} to the shopping list`) },
        'Add missing to list'),
        h('button', { type: 'button', disabled: busy,
          onClick: () => act(PLAN, addToPlanRequest(recipe.id, recipe.servings), response => `Planned for ${response.date}`) },
        'Add to weekly plan'))),
    notice && h('p', { role: 'status' }, notice))
}
