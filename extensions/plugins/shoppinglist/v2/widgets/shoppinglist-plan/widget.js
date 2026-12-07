import {
  PLAN, RECIPES, planPath, shiftWeek, setRequest, servingsRequest, clearRequest, cookedRequest, autofillRequest,
  generateRequest, settingsRequest, shortDate, generateSummary, plannedCount, announce, listen,
} from './logic.js'

export default function ShoppingListPlan({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [week, setWeek] = useState('')
  const [plan, setPlan] = useState(null)
  const [recipes, setRecipes] = useState([])
  const [settings, setSettings] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    api.request(RECIPES).then(result => { if (mounted.current) setRecipes(result.recipes || []) }).catch(() => {})
    return () => { mounted.current = false }
  }, [api])

  const load = useCallback(() => api.request(planPath(week)).then(result => {
    if (!mounted.current) return
    setPlan(result)
    setSettings(current => current || result.settings)
  }).catch(cause => { if (mounted.current) setError(cause.message) }), [api, week])

  useEffect(() => { load() }, [load])
  useEffect(() => listen(() => load()), [load])

  function send(body, message) {
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    api.request(PLAN, body).then(result => {
      if (!mounted.current) return
      if (result.plan) setPlan(result.plan)
      if (result.settings) { setSettings(result.settings); load() }
      if (message) setNotice(message(result))
      announce()
    }).catch(cause => { if (mounted.current) setError(cause.message) })
      .finally(() => { if (mounted.current) setBusy(false) })
  }

  const monday = plan?.week
  return h('section', { className: 'shoppinglist-plan', 'aria-label': config?.title || 'Weekly dinner plan' },
    h('div', { style: { display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' } },
      h('button', { type: 'button', className: 'secondary', disabled: !monday, onClick: () => setWeek(shiftWeek(monday, -1)), 'aria-label': 'Previous week' }, '‹'),
      h('strong', null, monday ? `Week of ${shortDate(monday)}` : 'Loading…'),
      h('button', { type: 'button', className: 'secondary', disabled: !monday, onClick: () => setWeek(shiftWeek(monday, 1)), 'aria-label': 'Next week' }, '›'),
      week && h('button', { type: 'button', className: 'secondary', onClick: () => setWeek('') }, 'This week')),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    plan && h('table', { style: { width: '100%', marginTop: 8, borderCollapse: 'collapse' } },
      h('tbody', null, plan.days.map(day => h('tr', { key: day.date, style: { opacity: day.past ? 0.6 : 1, borderBottom: '1px solid rgba(127,127,127,.25)' } },
        h('th', { scope: 'row', style: { textAlign: 'left', padding: 4, whiteSpace: 'nowrap' } },
          `${day.weekday} ${shortDate(day.date)}`, plan.trips.includes(day.date) ? ' 🛒' : ''),
        h('td', { style: { padding: 4 } },
          h('select', { 'aria-label': `Dinner ${day.weekday}`, value: day.recipe?.id || '', disabled: busy,
            onChange: event => event.target.value
              ? send(setRequest(day.date, event.target.value, day.servings))
              : day.recipe && send(clearRequest(day.date)) },
          h('option', { value: '' }, '— no dinner planned —'),
          day.recipe && !recipes.some(recipe => recipe.id === day.recipe.id) && h('option', { value: day.recipe.id }, day.recipe.title),
          recipes.map(recipe => h('option', { key: recipe.id, value: recipe.id }, recipe.title))),
          day.cooked && h('span', { style: { marginLeft: 6 } }, '✓ cooked')),
        h('td', { style: { padding: 4, whiteSpace: 'nowrap' } },
          day.recipe && h('input', { type: 'number', min: 1, max: 40, value: day.servings, style: { width: 52 }, 'aria-label': `Servings ${day.weekday}`,
            disabled: busy, onChange: event => { const value = Number(event.target.value); if (value >= 1 && value <= 40) send(servingsRequest(day.date, value)) } }),
          day.recipe && ' pers.'),
        h('td', { style: { padding: 4, whiteSpace: 'nowrap' } },
          day.recipe && !day.cooked && h('button', { type: 'button', className: 'secondary', disabled: busy, title: 'Takes its ingredients out of the pantry',
            onClick: () => send(cookedRequest(day.date), result => result.used_up.length ? `Used up: ${result.used_up.join(', ')}` : 'Marked as cooked') }, 'Cooked'),
          day.recipe && h('button', { type: 'button', className: 'secondary', disabled: busy, 'aria-label': `Clear ${day.weekday}`,
            onClick: () => send(clearRequest(day.date)) }, '×')))))),
    plan && h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 } },
      h('button', { type: 'button', disabled: busy, onClick: () => send(autofillRequest(monday),
        result => result.filled.length ? `Filled ${result.filled.length} day(s), favouring offers and what is at home` : 'Every remaining day already has a dinner') }, 'Auto-fill week'),
      h('button', { type: 'button', disabled: busy || plannedCount(plan) === 0, onClick: () => send(generateRequest(monday), generateSummary) }, 'Generate shopping list')),
    notice && h('p', { role: 'status' }, notice),
    plan && h('p', { style: { fontSize: '0.9em', opacity: 0.85 } }, `Shopping trips: ${plan.trips.map(shortDate).join(', ')} (🛒)`),
    settings && h('details', null, h('summary', null, 'Settings'),
      h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginTop: 6 } },
        h('label', null, 'Shopping trips per week ', h('select', { value: settings.trips_per_week,
          onChange: event => setSettings({ ...settings, trips_per_week: Number(event.target.value) }) }, [1, 2, 3, 4].map(n => h('option', { key: n, value: n }, n)))),
        h('label', null, 'Extra store must save at least ', h('input', { type: 'number', min: 0, max: 1000, value: settings.store_threshold, style: { width: 64 },
          onChange: event => setSettings({ ...settings, store_threshold: event.target.value }) }), ' kr.'),
        h('label', null, 'Default servings ', h('input', { type: 'number', min: 1, max: 40, value: settings.default_servings, style: { width: 52 },
          onChange: event => setSettings({ ...settings, default_servings: event.target.value }) })),
        h('button', { type: 'button', className: 'secondary', disabled: busy, onClick: () => send(settingsRequest(settings), () => 'Settings saved') }, 'Save settings'))))
}
