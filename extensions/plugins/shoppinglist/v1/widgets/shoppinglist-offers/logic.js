// Pure helpers for the weekly offers widget (tested with node --test).

export const OFFERS = '/api/v1/shoppinglist/Offers/'
export const STORES = [
  { store: '', name: 'All stores' },
  { store: 'netto', name: 'Netto' },
  { store: 'rema1000', name: 'Rema 1000' },
  { store: 'foetex', name: 'Føtex' },
  { store: 'kvickly', name: 'Kvickly' },
]

export function offersPath(store, query) {
  const params = new URLSearchParams()
  if (store) params.set('store', store)
  const text = String(query || '').trim()
  if (text) params.set('q', text.slice(0, 100))
  const search = params.toString()
  return search ? `${OFFERS}?${search}` : OFFERS
}

export function formatPrice(price, currency = 'DKK') {
  if (typeof price !== 'number' || !Number.isFinite(price)) return ''
  const amount = price.toFixed(2).replace('.', ',')
  return currency === 'DKK' ? `${amount} kr.` : `${amount} ${currency}`
}

export function savings(offer) {
  if (typeof offer?.pre_price !== 'number' || offer.pre_price <= offer.price) return ''
  return `save ${formatPrice(Math.round((offer.pre_price - offer.price) * 100) / 100, offer.currency)}`
}

export function validity(offer) {
  const day = iso => (typeof iso === 'string' && iso.length >= 10 ? `${Number(iso.slice(8, 10))}/${Number(iso.slice(5, 7))}` : '')
  const from = day(offer?.valid_from)
  const to = day(offer?.valid_to)
  if (from && to) return `${from}–${to}`
  if (to) return `until ${to}`
  return from ? `from ${from}` : ''
}

export function statusLine(store) {
  if (store.status === 'ok') return `${store.name}: ${store.count} offers`
  if (store.status === 'error') return `${store.name}: unavailable (${store.error})${store.count ? `, showing ${store.count} saved offers` : ''}`
  return `${store.name}: not fetched yet`
}
