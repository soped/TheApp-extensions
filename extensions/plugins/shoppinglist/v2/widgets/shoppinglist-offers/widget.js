import { OFFERS, STORES, offersPath, formatPrice, savings, validity, statusLine } from './logic.js'

export default function ShoppingListOffers({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [store, setStore] = useState(config?.store || '')
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(() => api.request(offersPath(store, search)).then(result => {
    if (mounted.current) { setData(result); setError('') }
  }).catch(cause => { if (mounted.current) setError(cause.message) }), [api, store, search])

  useEffect(() => { load() }, [load])

  function refresh() {
    setBusy(true)
    setNotice('')
    setError('')
    api.request(OFFERS, { action: 'refresh' }).then(result => {
      if (mounted.current) setNotice(`Fetched ${result.refreshed.length} stores`)
      return load()
    }).catch(cause => { if (mounted.current) setError(cause.message) })
      .finally(() => { if (mounted.current) setBusy(false) })
  }

  const offers = data?.offers || []
  return h('section', { className: 'shoppinglist-offers', 'aria-label': config?.title || 'Weekly offers' },
    h('form', {
      onSubmit: event => { event.preventDefault(); setSearch(query) },
      style: { display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 },
    },
      h('label', null, 'Store ',
        h('select', { value: store, onChange: event => setStore(event.target.value) },
          STORES.map(option => h('option', { key: option.store, value: option.store }, option.name)))),
      h('label', { style: { flex: '1 1 140px' } }, 'Search ',
        h('input', { value: query, maxLength: 100, placeholder: 'kaffe', onChange: event => setQuery(event.target.value), style: { width: '100%' } })),
      h('button', { type: 'submit', style: { alignSelf: 'flex-end' } }, 'Search'),
      h('button', { type: 'button', className: 'secondary', disabled: busy, onClick: refresh, style: { alignSelf: 'flex-end' } },
        busy ? 'Fetching…' : 'Fetch latest offers')),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    notice && h('p', { role: 'status' }, notice),
    data === null && !error && h('p', null, 'Loading offers…'),
    data && h('p', { style: { fontSize: '0.85em', opacity: 0.8 } }, (data.stores || []).map(statusLine).join(' · ')),
    data && offers.length === 0 && h('p', null, 'No current offers match.'),
    offers.length > 0 && h('table', { style: { width: '100%', borderCollapse: 'collapse' } },
      h('thead', null, h('tr', null, ['Product', 'Store', 'Price', 'Valid'].map(label =>
        h('th', { key: label, style: { textAlign: 'left', padding: 4 } }, label)))),
      h('tbody', null, offers.map(offer => h('tr', { key: offer.id, style: { borderTop: '1px solid rgba(127,127,127,.25)' } },
        h('td', { style: { padding: 4 } }, offer.product, offer.quantity ? h('span', { style: { opacity: 0.75 } }, ` ${offer.quantity}`) : null),
        h('td', { style: { padding: 4 } }, offer.store_name),
        h('td', { style: { padding: 4, whiteSpace: 'nowrap' } }, formatPrice(offer.price, offer.currency),
          savings(offer) ? h('div', { style: { fontSize: '0.8em', opacity: 0.8 } }, savings(offer)) : null),
        h('td', { style: { padding: 4, whiteSpace: 'nowrap' } }, validity(offer)))))),
    data && data.total > offers.length && h('p', { style: { fontSize: '0.85em' } },
      `Showing ${offers.length} of ${data.total} offers; search to narrow down.`))
}
