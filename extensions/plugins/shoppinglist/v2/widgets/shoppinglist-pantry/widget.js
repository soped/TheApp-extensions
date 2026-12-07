import { PANTRY, addRequest, stillHaveRequest, goneRequest, freshness, byCategory, announce, listen } from './logic.js'

export default function ShoppingListPantry({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [data, setData] = useState(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(() => api.request(PANTRY).then(result => {
    if (mounted.current) setData(result)
  }).catch(cause => { if (mounted.current) setError(cause.message) }), [api])

  useEffect(() => { load() }, [load])
  useEffect(() => listen(() => load()), [load])

  function send(body) {
    if (!body || busy) return Promise.resolve()
    setBusy(true)
    setError('')
    return api.request(PANTRY, body).then(() => { load(); announce() })
      .catch(cause => { if (mounted.current) setError(cause.message) })
      .finally(() => { if (mounted.current) setBusy(false) })
  }

  const row = (item, buttons) => h('li', { key: item.id, style: { display: 'flex', gap: 6, alignItems: 'center', padding: '3px 0' } },
    h('span', { style: { flex: 1 } }, item.name, h('span', { style: { fontSize: '0.85em', opacity: 0.75 } }, ` · ${freshness(item)}`)), buttons)

  return h('section', { className: 'shoppinglist-pantry', 'aria-label': config?.title || 'Pantry' },
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    !data && !error && h('p', null, 'Loading pantry…'),
    data && data.quick_check.length > 0 && h('div', { style: { border: '1px solid #f9a825', borderRadius: 8, padding: 8, marginBottom: 8 } },
      h('strong', null, `Quick check (${data.quick_check.length})`),
      h('ul', { style: { listStyle: 'none', padding: 0, margin: '4px 0' } }, data.quick_check.map(item => row(item, [
        h('button', { key: 'have', type: 'button', disabled: busy, onClick: () => send(stillHaveRequest(item.id)) }, 'Still have'),
        h('button', { key: 'gone', type: 'button', className: 'secondary', disabled: busy, onClick: () => send(goneRequest(item.id)) }, 'Gone'),
      ])))),
    data && data.use_soon.length > 0 && h('p', null, h('strong', null, 'Use soon: '), data.use_soon.map(item => `${item.name} (${freshness(item)})`).join(', ')),
    data && data.items.length === 0 && h('p', null, 'Nothing recorded yet. Items you tick off the shopping list appear here automatically.'),
    data && byCategory(data.items).map(group => h('div', { key: group.category },
      h('h4', { style: { margin: '6px 0 2px', textTransform: 'capitalize' } }, group.category),
      h('ul', { style: { listStyle: 'none', padding: 0, margin: 0 } }, group.items.map(item => row(item,
        h('button', { type: 'button', className: 'secondary', disabled: busy, 'aria-label': `${item.name} is gone`, onClick: () => send(goneRequest(item.id)) }, 'Gone')))))),
    h('form', { onSubmit: event => { event.preventDefault(); send(addRequest(name)).then(() => { if (mounted.current) setName('') }) },
      style: { display: 'flex', gap: 6, marginTop: 8 } },
    h('input', { value: name, maxLength: 100, placeholder: 'Add something you have, e.g. ris', 'aria-label': 'Pantry item',
      onChange: event => setName(event.target.value), style: { flex: 1 } }),
    h('button', { type: 'submit', disabled: busy || !name.trim() }, 'Add')),
    h('p', { style: { fontSize: '0.85em', opacity: 0.8 } }, 'Salt, pepper, oil, spices and other staples are always assumed at home.'))
}
