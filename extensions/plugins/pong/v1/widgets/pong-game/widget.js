import { mountPong } from './engine.js'

const CSS = `
.pong-widget{display:flex;flex-direction:column;gap:8px}
.pong-widget .pong-host{position:relative;outline:none;background:#05060a;border-radius:8px;overflow:hidden}
.pong-widget .pong-host:focus-visible{box-shadow:0 0 0 2px #39d98a}
.pong-widget .pong-host:fullscreen{display:flex;align-items:center;justify-content:center;border-radius:0}
.pong-widget .pong-bar{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.pong-widget .pong-bar small{opacity:.75}
`

export default function PongGame({ React }) {
  const h = React.createElement
  const host = React.useRef(null)

  React.useEffect(() => {
    if (!host.current) return undefined
    const game = mountPong(host.current, { fill: false })
    return () => game.destroy()
  }, [])

  function fullScreen() {
    const element = host.current
    if (!element || typeof element.requestFullscreen !== 'function') return
    element.requestFullscreen().then(() => element.focus()).catch(cause => {
      console.warn('Full screen was refused', cause)
    })
  }

  return h('section', { className: 'pong-widget' },
    h('style', null, CSS),
    h('div', {
      ref: host,
      className: 'pong-host',
      tabIndex: 0,
      'aria-label': 'Pong game. Click to focus, then use W/S and arrow keys.',
    }),
    h('div', { className: 'pong-bar' },
      h('small', null, 'Click the court to play · W/S and ↑/↓ · drag on touch · P pause · M mute'),
      h('button', { type: 'button', className: 'secondary', onClick: fullScreen }, 'Full screen')))
}
