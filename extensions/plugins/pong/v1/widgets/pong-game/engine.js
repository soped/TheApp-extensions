// Browser glue for Pong: canvas sizing, the requestAnimationFrame loop, keyboard and
// touch input, drawing and sound. Shared by the workspace widget and the public start page.
import {
  WIDTH, HEIGHT, ASPECT, TOP, PADDLE_W, PADDLE_H, LEFT_X, RIGHT_X, BALL, BUTTONS, WIN_SCORE,
  createGame, update, keyAction, command, tap, touchSide, fitCourt, sideName, winnerMessage, statusText,
} from './game.js'
import { createSound } from './sound.js'

export const COLORS = {
  court: '#0b0d12',
  scoreArea: '#05060a',
  rule: '#2a2f3a',
  dash: 'rgba(242, 244, 248, 0.35)',
  ink: '#f2f4f8',
  dim: '#9aa3b2',
  accent: '#39d98a',
  veil: 'rgba(5, 6, 10, 0.72)',
}
export const DASH = 14
export const GAP = 12
const MONO = 'ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace'

function text(ctx, value, x, y, size, color = COLORS.ink, align = 'center', weight = 'bold') {
  ctx.font = `${weight} ${size}px ${MONO}`
  ctx.textAlign = align
  ctx.textBaseline = 'middle'
  ctx.fillStyle = color
  ctx.fillText(value, x, y)
}

function button(ctx, area, label, size = 18, active = false) {
  ctx.fillStyle = active ? COLORS.accent : COLORS.scoreArea
  ctx.fillRect(area.x, area.y, area.w, area.h)
  ctx.strokeStyle = active ? COLORS.accent : COLORS.dim
  ctx.lineWidth = 2
  ctx.strokeRect(area.x, area.y, area.w, area.h)
  text(ctx, label, area.x + area.w / 2, area.y + area.h / 2 + 1, size, active ? COLORS.scoreArea : COLORS.ink)
}

function veil(ctx) {
  ctx.fillStyle = COLORS.veil
  ctx.fillRect(0, TOP, WIDTH, HEIGHT - TOP)
}

// Draws one frame in court units; the caller sets the canvas transform.
export function drawGame(ctx, state, { muted = false } = {}) {
  // Court and score area.
  ctx.fillStyle = COLORS.court
  ctx.fillRect(0, 0, WIDTH, HEIGHT)
  ctx.fillStyle = COLORS.scoreArea
  ctx.fillRect(0, 0, WIDTH, TOP)
  ctx.fillStyle = COLORS.rule
  ctx.fillRect(0, TOP - 2, WIDTH, 2)

  // Dashed centre line.
  ctx.fillStyle = COLORS.dash
  for (let y = TOP + GAP / 2; y < HEIGHT; y += DASH + GAP) {
    ctx.fillRect(WIDTH / 2 - 2, y, 4, Math.min(DASH, HEIGHT - y))
  }

  // Scores.
  text(ctx, String(state.score.left), WIDTH / 4, TOP / 2 + 2, 40)
  text(ctx, String(state.score.right), (WIDTH * 3) / 4, TOP / 2 + 2, 40)
  if (state.mode) {
    text(ctx, sideName(state, 'left').toUpperCase(), 16, TOP / 2, 12, COLORS.dim, 'left', 'normal')
    text(ctx, sideName(state, 'right').toUpperCase(), WIDTH - 16, TOP / 2, 12, COLORS.dim, 'right', 'normal')
  }

  // Pause and mute buttons (also tappable on touch screens).
  if (state.phase !== 'menu') button(ctx, BUTTONS.pause, state.phase === 'paused' ? '▶' : 'II', 16)
  button(ctx, BUTTONS.mute, '♪', 18)
  if (muted) {
    const { x, y, w, h } = BUTTONS.mute
    ctx.strokeStyle = '#ff6b6b'
    ctx.lineWidth = 3
    ctx.beginPath()
    ctx.moveTo(x + 8, y + h - 6)
    ctx.lineTo(x + w - 8, y + 6)
    ctx.stroke()
  }

  // Paddles and ball.
  ctx.fillStyle = COLORS.ink
  ctx.fillRect(LEFT_X, state.left.y, PADDLE_W, PADDLE_H)
  ctx.fillRect(RIGHT_X, state.right.y, PADDLE_W, PADDLE_H)
  if (state.phase === 'serve' || state.phase === 'playing' || state.phase === 'paused') {
    ctx.fillRect(state.ball.x, state.ball.y, BALL, BALL)
  }

  // Overlays.
  if (state.phase === 'menu') {
    veil(ctx)
    text(ctx, 'PONG', WIDTH / 2, 160, 64, COLORS.accent)
    button(ctx, BUTTONS.onePlayer, '1 PLAYER', 22)
    button(ctx, BUTTONS.twoPlayers, '2 PLAYERS', 22)
    text(ctx, 'Left: W / S    Right: ↑ / ↓    Touch: drag on your half', WIDTH / 2, 400, 15, COLORS.dim, 'center', 'normal')
    text(ctx, `P / Esc pause    M mute    First to ${WIN_SCORE} wins`, WIDTH / 2, 428, 15, COLORS.dim, 'center', 'normal')
    text(ctx, 'Press 1 or 2, or tap a button', WIDTH / 2, 462, 13, COLORS.dim, 'center', 'normal')
  } else if (state.phase === 'paused') {
    veil(ctx)
    text(ctx, 'PAUSED', WIDTH / 2, 250, 48)
    text(ctx, 'Press P / Esc or tap to resume', WIDTH / 2, 310, 18, COLORS.dim, 'center', 'normal')
  } else if (state.phase === 'over') {
    veil(ctx)
    text(ctx, winnerMessage(state), WIDTH / 2, 220, 48, COLORS.accent)
    text(ctx, `${state.score.left} – ${state.score.right}`, WIDTH / 2, 280, 28)
    text(ctx, 'Press Space or tap to play again', WIDTH / 2, 340, 18, COLORS.dim, 'center', 'normal')
    text(ctx, 'Press 1 or 2 to switch mode', WIDTH / 2, 370, 14, COLORS.dim, 'center', 'normal')
  }
}

// Keys typed into form fields or used to activate links/buttons are not game input.
function ignoredTarget(target) {
  return Boolean(target && typeof target.closest === 'function'
    && target.closest('a[href], button, input, textarea, select, [contenteditable=""], [contenteditable="true"]'))
}

/**
 * Mount a Pong game into `host`. Returns { state, destroy }.
 *   fill: size to the host's box (full page / full screen) instead of the host's width.
 *   keyTarget: element receiving keyboard events (the window for a full page).
 */
export function mountPong(host, { fill = false, keyTarget = host, random = Math.random, sound = createSound() } = {}) {
  const doc = host.ownerDocument
  const view = doc.defaultView
  const canvas = doc.createElement('canvas')
  canvas.className = 'pong-canvas'
  canvas.setAttribute('role', 'img')
  canvas.setAttribute('aria-label', 'Pong court')
  canvas.style.display = 'block'
  canvas.style.margin = '0 auto'
  canvas.style.touchAction = 'none'
  canvas.style.userSelect = 'none'
  const live = doc.createElement('p')
  live.setAttribute('aria-live', 'polite')
  live.style.cssText = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);margin:0'
  host.append(canvas, live)
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Canvas 2D is not supported by this browser')

  const state = createGame()
  const held = new Map() // key code -> { hold, dir }
  const pointers = new Map() // pointer id -> side
  const targets = { left: null, right: null }
  let fit = null
  let frame = 0
  let last = null

  function draw() {
    if (!fit) return
    ctx.setTransform(fit.scale, 0, 0, fit.scale, 0, 0)
    drawGame(ctx, state, { muted: sound.muted })
  }

  function resize() {
    const full = fill || doc.fullscreenElement === host
    const width = host.clientWidth
    const height = full ? host.clientHeight : Math.min(width / ASPECT, view.innerHeight * 0.8)
    const next = fitCourt(width, height, view.devicePixelRatio || 1)
    if (fit && next.pixelWidth === fit.pixelWidth && next.pixelHeight === fit.pixelHeight
      && next.cssWidth === fit.cssWidth) return
    fit = next
    canvas.style.width = `${fit.cssWidth}px`
    canvas.style.height = `${fit.cssHeight}px`
    canvas.width = fit.pixelWidth
    canvas.height = fit.pixelHeight
    draw()
  }

  function direction(side) {
    let sum = 0
    for (const action of held.values()) if (action.hold === side) sum += action.dir
    return Math.max(-1, Math.min(1, sum))
  }

  function controls() {
    if (state.mode === '1p') {
      // One player owns the left paddle and may use either set of keys.
      return { left: { dir: Math.max(-1, Math.min(1, direction('left') + direction('right'))), target: targets.left } }
    }
    return {
      left: { dir: direction('left'), target: targets.left },
      right: { dir: direction('right'), target: targets.right },
    }
  }

  function pauseIfRunning() {
    held.clear()
    if (state.phase === 'playing' || state.phase === 'serve') command(state, 'pause')
  }

  function onKeyDown(event) {
    if (ignoredTarget(event.target)) return
    const action = keyAction(event.code, event.key)
    if (!action) return
    event.preventDefault()
    sound.unlock()
    if (action.hold) {
      held.set(event.code || event.key, action)
      return
    }
    if (event.repeat) return
    if (command(state, action.command, random) === 'mute') sound.toggleMute()
    draw()
  }

  function onKeyUp(event) {
    held.delete(event.code || event.key)
  }

  function courtPoint(event) {
    const rect = canvas.getBoundingClientRect()
    return {
      x: ((event.clientX - rect.left) / (rect.width || 1)) * WIDTH,
      y: ((event.clientY - rect.top) / (rect.height || 1)) * HEIGHT,
    }
  }

  function onPointerDown(event) {
    if (event.button > 0) return
    event.preventDefault()
    sound.unlock()
    if (keyTarget === host && typeof host.focus === 'function') host.focus({ preventScroll: true })
    const point = courtPoint(event)
    const result = tap(state, point.x, point.y, random)
    if (result === 'mute') sound.toggleMute()
    if (result === 'drag') {
      const side = touchSide(state, point.x)
      pointers.set(event.pointerId, side)
      targets[side] = point.y
      if (typeof canvas.setPointerCapture === 'function') canvas.setPointerCapture(event.pointerId)
    }
    draw()
  }

  function onPointerMove(event) {
    const side = pointers.get(event.pointerId)
    if (side) targets[side] = courtPoint(event).y
  }

  function onPointerEnd(event) {
    const side = pointers.get(event.pointerId)
    if (!side) return
    pointers.delete(event.pointerId)
    if (![...pointers.values()].includes(side)) targets[side] = null
  }

  function onVisibility() {
    if (doc.visibilityState === 'hidden') pauseIfRunning()
  }

  function tick(time) {
    const dt = last === null ? 0 : (time - last) / 1000
    last = time
    update(state, dt, controls(), random)
    for (const name of state.events.splice(0)) sound.play(name)
    draw()
    const status = statusText(state)
    if (live.textContent !== status) live.textContent = status
    frame = view.requestAnimationFrame(tick)
  }

  const blurTarget = keyTarget === host ? host : view
  const blurEvent = keyTarget === host ? 'focusout' : 'blur'
  keyTarget.addEventListener('keydown', onKeyDown)
  keyTarget.addEventListener('keyup', onKeyUp)
  blurTarget.addEventListener(blurEvent, pauseIfRunning)
  canvas.addEventListener('pointerdown', onPointerDown)
  canvas.addEventListener('pointermove', onPointerMove)
  canvas.addEventListener('pointerup', onPointerEnd)
  canvas.addEventListener('pointercancel', onPointerEnd)
  doc.addEventListener('visibilitychange', onVisibility)
  doc.addEventListener('fullscreenchange', resize)
  view.addEventListener('resize', resize)
  const observer = typeof view.ResizeObserver === 'function' ? new view.ResizeObserver(resize) : null
  if (observer) observer.observe(host)

  resize()
  frame = view.requestAnimationFrame(tick)

  return {
    state,
    destroy() {
      view.cancelAnimationFrame(frame)
      keyTarget.removeEventListener('keydown', onKeyDown)
      keyTarget.removeEventListener('keyup', onKeyUp)
      blurTarget.removeEventListener(blurEvent, pauseIfRunning)
      doc.removeEventListener('visibilitychange', onVisibility)
      doc.removeEventListener('fullscreenchange', resize)
      view.removeEventListener('resize', resize)
      if (observer) observer.disconnect()
      canvas.remove()
      live.remove()
    },
  }
}
