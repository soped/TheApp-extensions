import { tripsPath, planLabel, itemLine, tripTitle, formatPrice, listen } from './logic.js'

export default function ShoppingListTrips({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [threshold, setThreshold] = useState('')
  const [applied, setApplied] = useState('')
  const [data, setData] = useState(null)
  const [picked, setPicked] = useState({})
  const [error, setError] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(() => api.request(tripsPath({ threshold: applied })).then(result => {
    if (!mounted.current) return
    setData(result)
    setPicked({})
    setError('')
    setThreshold(current => current === '' ? String(result.threshold) : current)
  }).catch(cause => { if (mounted.current) setError(cause.message) }), [api, applied])

  useEffect(() => { load() }, [load])
  useEffect(() => listen(() => load()), [load])

  return h('section', { className: 'shoppinglist-trips', 'aria-label': config?.title || 'Shopping trips' },
    h('form', { onSubmit: event => { event.preventDefault(); setApplied(threshold) }, style: { display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' } },
      h('label', null, 'Visit another store only if it saves at least ',
        h('input', { type: 'number', min: 0, max: 1000, value: threshold, style: { width: 64 }, onChange: event => setThreshold(event.target.value) }), ' kr.'),
      h('button', { type: 'submit', className: 'secondary' }, 'Update'),
      h('button', { type: 'button', className: 'secondary', onClick: load }, 'Reload')),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    !data && !error && h('p', null, 'Planning trips…'),
    data && data.trips.every(trip => trip.items === 0) && h('p', null, 'Nothing to buy this week. Generate the shopping list from the weekly plan or add items.'),
    data && data.trips.filter(trip => trip.items > 0).map(trip => {
      const index = picked[trip.trip] ?? trip.chosen
      const plan = trip.plans[index]
      return h('article', { key: trip.trip, style: { marginTop: 10, border: '1px solid rgba(127,127,127,.35)', borderRadius: 8, padding: 8 } },
        h('h3', { style: { margin: '0 0 6px', fontSize: '1.05em' } }, tripTitle(trip)),
        trip.plans.length > 1 && h('div', { role: 'radiogroup', 'aria-label': `Store plans for trip ${trip.trip}`, style: { display: 'grid', gap: 4 } },
          trip.plans.map((option, position) => h('label', { key: position },
            h('input', { type: 'radio', name: `trip-${trip.trip}`, checked: position === index,
              onChange: () => setPicked({ ...picked, [trip.trip]: position }) }),
            ` ${planLabel(option)}${position === trip.chosen ? ' ← recommended' : ''}`))),
        plan && plan.stores.map(store => h('div', { key: store.store || 'any', style: { marginTop: 6 } },
          h('strong', null, store.store_name, store.total ? ` - offers ${formatPrice(store.total)}` : ''),
          h('ul', { style: { margin: '2px 0', paddingLeft: 18 } }, store.items.map(line => h('li', { key: line.id },
            line.offer && h('span', { style: { background: '#2e7d32', color: '#fff', borderRadius: 4, padding: '0 4px', fontSize: '0.8em', marginRight: 4 } }, 'Tilbud'),
            itemLine(line)))))),
        trip.unpriced_items > 0 && h('p', { style: { fontSize: '0.85em', opacity: 0.8, margin: '4px 0 0' } },
          `${trip.unpriced_items} item(s) without a current offer go to a store you visit anyway.`))
    }))
}
