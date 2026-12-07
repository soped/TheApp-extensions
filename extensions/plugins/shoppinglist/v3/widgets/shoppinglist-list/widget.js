import {
  ITEMS, DEALS, addRequest, checkRequest, removeRequest, clearCheckedRequest,
  clearAllRequest, undoClearAllRequest, clearAllQuestion, undoToast, UNDO_SECONDS,
  describeDeal, formatPrice, storeSummary, sourceProblems, recipesLine, saleBadge, announce, listen,
} from './logic.js'

export default function ShoppingList({ React, api, config }) {
  const h = React.createElement
  const { useState, useEffect, useRef, useCallback } = React
  const [items, setItems] = useState(null)
  const [stores, setStores] = useState([])
  const [name, setName] = useState('')
  const [quantity, setQuantity] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [toast, setToast] = useState(null)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(() => api.request(DEALS).then(result => {
    if (!mounted.current) return
    setItems(result.items || [])
    setStores(result.stores || [])
  }).catch(cause => { if (mounted.current) setError(cause.message) }), [api])

  useEffect(() => { load() }, [load])
  // Other widgets (roulette, recipes, plan, pantry) announce changes to the list.
  const quiet = useRef(false)
  useEffect(() => listen(() => { if (!quiet.current) load() }), [load])
  // The undo toast disappears after UNDO_SECONDS.
  useEffect(() => {
    if (!toast) return undefined
    const timer = setTimeout(() => { if (mounted.current) setToast(null) }, UNDO_SECONDS * 1000)
    return () => clearTimeout(timer)
  }, [toast])

  function change(body) {
    if (!body || busy) return Promise.resolve()
    setBusy(true)
    setError('')
    return api.request(ITEMS, body).then(result => {
      // Checking off fills the pantry; tell the other widgets without reloading this one twice.
      quiet.current = true
      try { announce() } finally { quiet.current = false }
      return load().then(() => result)
    }).catch(cause => {
      if (mounted.current) setError(cause.message)
    }).finally(() => { if (mounted.current) setBusy(false) })
  }

  function submit(event) {
    event.preventDefault()
    const body = addRequest(name, quantity)
    if (!body) return
    change(body).then(() => {
      if (mounted.current) { setName(''); setQuantity('') }
    })
  }

  function clearAll() {
    setConfirming(false)
    change(clearAllRequest()).then(result => {
      if (mounted.current) setToast(undoToast(result, 'Shopping list cleared'))
    })
  }

  function undo() {
    const current = toast
    setToast(null)
    if (current) change(undoClearAllRequest(current.token))
  }

  const summary = storeSummary(items)
  const problems = sourceProblems(stores)
  const checkedCount = (items || []).filter(item => item.checked).length

  return h('section', { className: 'shoppinglist-list', 'aria-label': config?.title || 'Shopping list' },
    h('form', { onSubmit: submit, style: { display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 } },
      h('label', { style: { flex: '2 1 160px' } }, 'Item ',
        h('input', { value: name, maxLength: 100, required: true, placeholder: 'e.g. mælk',
          onChange: event => setName(event.target.value), style: { width: '100%' } })),
      h('label', { style: { flex: '1 1 80px' } }, 'Amount ',
        h('input', { value: quantity, maxLength: 30, placeholder: '2 L',
          onChange: event => setQuantity(event.target.value), style: { width: '100%' } })),
      h('button', { type: 'submit', disabled: busy || !name.trim(), style: { alignSelf: 'flex-end' } }, 'Add')),
    error && h('p', { role: 'alert', style: { color: '#c62828' } }, error),
    items === null && !error && h('p', null, 'Loading list and offers…'),
    items && items.length === 0 && h('p', null, 'The list is empty. Add the first item above.'),
    items && items.length > 0 && h('ul', { style: { listStyle: 'none', padding: 0, margin: 0 } },
      items.map(item => h('li', { key: item.id, style: { display: 'flex', gap: 8, alignItems: 'flex-start', padding: '6px 0', borderBottom: '1px solid rgba(127,127,127,.25)' } },
        h('input', { type: 'checkbox', checked: item.checked, disabled: busy, 'aria-label': `Bought ${item.name}`,
          onChange: event => change(checkRequest(item.id, event.target.checked)), style: { marginTop: 4 } }),
        h('div', { style: { flex: 1, opacity: item.checked ? 0.6 : 1 } },
          h('div', { style: { textDecoration: item.checked ? 'line-through' : 'none', fontWeight: 600 } },
            item.name, item.quantity ? h('span', { style: { fontWeight: 400 } }, ` (${item.quantity})`) : null),
          item.best && !item.checked && h('span', { style: { display: 'inline-block', background: '#2e7d32', color: '#fff', borderRadius: 4,
            padding: '0 5px', fontSize: '0.8em', margin: '2px 0' } }, saleBadge(item)),
          item.recipes?.length > 0 && h('div', { style: { fontSize: '0.85em', fontStyle: 'italic' } }, recipesLine(item.recipes)),
          h('div', { style: { fontSize: '0.9em' } }, 'Best deal: ', describeDeal(item.best),
            item.matches > 1 ? ` · ${item.matches} matching offers` : ''),
          item.alternatives?.length > 0 && h('div', { style: { fontSize: '0.85em', opacity: 0.8 } }, 'Also: ',
            item.alternatives.map(offer => `${offer.store_name} ${formatPrice(offer.price, offer.currency)}`).join(', '))),
        h('button', { type: 'button', className: 'danger', disabled: busy, 'aria-label': `Remove ${item.name}`,
          onClick: () => change(removeRequest(item.id)) }, 'Remove')))),
    summary.length > 0 && h('div', { style: { marginTop: 10 } },
      h('strong', null, 'Where to shop: '),
      summary.map(entry => `${entry.name} - best for ${entry.count} item${entry.count === 1 ? '' : 's'} (${formatPrice(entry.total)})`).join('; ')),
    h('div', { style: { display: 'flex', gap: 6, marginTop: 10, flexWrap: 'wrap' } },
      h('button', { type: 'button', className: 'secondary', disabled: busy || checkedCount === 0,
        onClick: () => change(clearCheckedRequest()) }, `Remove checked (${checkedCount})`),
      h('button', { type: 'button', className: 'secondary', disabled: busy, onClick: () => { setError(''); load() } }, 'Reload'),
      h('button', { type: 'button', className: 'danger', disabled: busy || !items || items.length === 0 || confirming,
        'aria-haspopup': 'dialog', onClick: () => setConfirming(true), style: { marginLeft: 'auto' } }, 'Clear all…')),
    confirming && items && h('div', { role: 'alertdialog', 'aria-label': 'Clear the shopping list',
      style: { marginTop: 8, padding: 8, border: '1px solid #c62828', borderRadius: 6 } },
      h('p', { style: { margin: '0 0 6px' } }, clearAllQuestion(items.length)),
      h('div', { style: { display: 'flex', gap: 6 } },
        h('button', { type: 'button', className: 'danger', disabled: busy, onClick: clearAll }, 'Yes, clear all'),
        h('button', { type: 'button', className: 'secondary', autoFocus: true, onClick: () => setConfirming(false) }, 'Cancel'))),
    toast && h('div', { role: 'status', style: { position: 'sticky', bottom: 8, marginTop: 8, display: 'flex', gap: 10,
      alignItems: 'center', padding: '6px 10px', borderRadius: 6, background: '#323232', color: '#fff' } },
      h('span', { style: { flex: 1 } }, toast.message),
      h('button', { type: 'button', disabled: busy, onClick: undo }, 'Undo')),
    problems.length > 0 && h('p', { style: { fontSize: '0.85em', opacity: 0.8 } }, 'Offer sources unavailable: ', problems.join('; ')))
}
