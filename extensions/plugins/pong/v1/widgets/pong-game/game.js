// Pure Pong rules: no DOM, no timers. Everything is in logical court units and seconds,
// so the same state advances identically whatever the frame rate.

export const WIDTH = 800
export const HEIGHT = 500
export const ASPECT = WIDTH / HEIGHT
export const TOP = 60 // score area height; the playing field is TOP..HEIGHT
export const PADDLE_W = 12
export const PADDLE_H = 80
export const PADDLE_MARGIN = 24
export const LEFT_X = PADDLE_MARGIN
export const RIGHT_X = WIDTH - PADDLE_MARGIN - PADDLE_W
export const PADDLE_SPEED = 420 // keyboard, units per second
export const TOUCH_SPEED = 1800 // how fast a paddle chases a dragging finger
export const AI_SPEED = 250 // capped so the computer can be beaten
export const AI_DEADZONE = 10
export const BALL = 12
export const BALL_SPEED = 380
export const SPEED_STEP = 35
export const MAX_SPEED = 950
export const MAX_ANGLE = Math.PI / 3 // 60 degrees at the paddle's edge
export const SERVE_ANGLE = Math.PI / 6
export const SERVE_DELAY = 0.8
export const WIN_SCORE = 11
export const MAX_DT = 0.1 // longer frames (e.g. a background tab) are clamped

// Clickable regions in court units.
export const BUTTONS = {
  pause: { x: WIDTH / 2 - 52, y: 14, w: 40, h: 32 },
  mute: { x: WIDTH / 2 + 12, y: 14, w: 40, h: 32 },
  onePlayer: { x: WIDTH / 2 - 150, y: 230, w: 300, h: 56 },
  twoPlayers: { x: WIDTH / 2 - 150, y: 300, w: 300, h: 56 },
}

const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
export const clampPaddle = y => clamp(y, TOP, HEIGHT - PADDLE_H)
const centrePaddle = () => TOP + (HEIGHT - TOP - PADDLE_H) / 2

export function createGame() {
  return {
    phase: 'menu', // menu | serve | playing | paused | over
    resume: null, // phase to return to after a pause
    mode: null, // '1p' | '2p'
    left: { y: centrePaddle() },
    right: { y: centrePaddle() },
    ball: { x: (WIDTH - BALL) / 2, y: TOP + (HEIGHT - TOP - BALL) / 2, vx: 0, vy: 0, speed: BALL_SPEED },
    score: { left: 0, right: 0 },
    winner: null,
    serveTimer: 0,
    hits: 0,
    events: [],
  }
}

// Put the ball in the centre, aimed at `direction` (-1 left, +1 right), and wait briefly.
export function serve(state, direction, random = Math.random) {
  const angle = (random() * 2 - 1) * SERVE_ANGLE
  state.ball = {
    x: (WIDTH - BALL) / 2,
    y: TOP + (HEIGHT - TOP - BALL) / 2,
    vx: direction * BALL_SPEED * Math.cos(angle),
    vy: BALL_SPEED * Math.sin(angle),
    speed: BALL_SPEED,
  }
  state.hits = 0
  state.phase = 'serve'
  state.serveTimer = SERVE_DELAY
  return state
}

export function startMatch(state, mode, random = Math.random) {
  if (mode !== '1p' && mode !== '2p') throw new Error(`Unknown mode: ${mode}`)
  state.mode = mode
  state.score = { left: 0, right: 0 }
  state.winner = null
  state.resume = null
  state.left.y = centrePaddle()
  state.right.y = centrePaddle()
  state.events = []
  return serve(state, random() < 0.5 ? -1 : 1, random)
}

export function togglePause(state) {
  if (state.phase === 'paused') {
    state.phase = state.resume || 'playing'
    state.resume = null
  } else if (state.phase === 'playing' || state.phase === 'serve') {
    state.resume = state.phase
    state.phase = 'paused'
  }
  return state
}

// Where the computer wants its paddle: the ball when it is coming, else the middle.
export function aiTarget(state) {
  const { ball } = state
  return ball.vx > 0 ? ball.y + BALL / 2 : TOP + (HEIGHT - TOP) / 2
}

function movePaddle(paddle, control, dt) {
  if (control && typeof control.target === 'number') {
    const goal = control.target - PADDLE_H / 2
    const step = TOUCH_SPEED * dt
    paddle.y += clamp(goal - paddle.y, -step, step)
  } else if (control && control.dir) {
    paddle.y += clamp(control.dir, -1, 1) * PADDLE_SPEED * dt
  }
  paddle.y = clampPaddle(paddle.y)
}

function moveAi(state, dt) {
  const paddle = state.right
  const offset = aiTarget(state) - (paddle.y + PADDLE_H / 2)
  if (Math.abs(offset) > AI_DEADZONE) {
    const step = AI_SPEED * dt
    paddle.y += clamp(offset, -step, step)
  }
  paddle.y = clampPaddle(paddle.y)
}

function bounce(state, paddle, direction, ballY) {
  const { ball } = state
  const relative = clamp((ballY + BALL / 2 - (paddle.y + PADDLE_H / 2)) / ((PADDLE_H + BALL) / 2), -1, 1)
  const angle = relative * MAX_ANGLE
  ball.speed = Math.min(ball.speed + SPEED_STEP, MAX_SPEED)
  ball.vx = direction * ball.speed * Math.cos(angle)
  ball.vy = ball.speed * Math.sin(angle)
  state.hits += 1
  state.events.push('paddle')
}

function point(state, side) {
  state.score[side] += 1
  if (state.score[side] >= WIN_SCORE) {
    state.winner = side
    state.phase = 'over'
    state.events.push('win')
    return
  }
  state.events.push('point')
  return side === 'left' ? 1 : -1 // serve toward the player who conceded
}

// Advance the ball in sub-steps no longer than half its size, and test paddles by
// sweeping across the paddle face, so even the fastest ball cannot tunnel through.
function moveBall(state, dt, random) {
  const { ball } = state
  const distance = Math.hypot(ball.vx, ball.vy) * dt
  const steps = Math.max(1, Math.ceil(distance / (BALL / 2)))
  const h = dt / steps
  for (let i = 0; i < steps; i++) {
    const px = ball.x
    const py = ball.y
    ball.x += ball.vx * h
    ball.y += ball.vy * h
    if (ball.y < TOP) {
      ball.y = 2 * TOP - ball.y
      ball.vy = Math.abs(ball.vy)
      state.events.push('wall')
    } else if (ball.y + BALL > HEIGHT) {
      ball.y = 2 * (HEIGHT - BALL) - ball.y
      ball.vy = -Math.abs(ball.vy)
      state.events.push('wall')
    }
    const leftFace = LEFT_X + PADDLE_W
    if (ball.vx < 0 && px >= leftFace && ball.x < leftFace) {
      const y = py + (ball.y - py) * ((px - leftFace) / (px - ball.x))
      if (y + BALL >= state.left.y && y <= state.left.y + PADDLE_H) {
        ball.x = leftFace
        ball.y = clamp(y, TOP, HEIGHT - BALL)
        bounce(state, state.left, 1, y)
        continue
      }
    }
    if (ball.vx > 0 && px + BALL <= RIGHT_X && ball.x + BALL > RIGHT_X) {
      const y = py + (ball.y - py) * ((RIGHT_X - (px + BALL)) / (ball.x - px))
      if (y + BALL >= state.right.y && y <= state.right.y + PADDLE_H) {
        ball.x = RIGHT_X - BALL
        ball.y = clamp(y, TOP, HEIGHT - BALL)
        bounce(state, state.right, -1, y)
        continue
      }
    }
    if (ball.x + BALL < 0 || ball.x > WIDTH) {
      const direction = point(state, ball.x > WIDTH ? 'left' : 'right')
      if (direction) serve(state, direction, random)
      return
    }
  }
}

// input: { left: {dir, target}, right: {dir, target} }; dir is -1..1, target a court y.
export function update(state, dt, input = {}, random = Math.random) {
  const step = clamp(Number(dt) || 0, 0, MAX_DT)
  if (!step || (state.phase !== 'serve' && state.phase !== 'playing')) return state
  movePaddle(state.left, input.left, step)
  if (state.mode === '1p') moveAi(state, step)
  else movePaddle(state.right, input.right, step)
  if (state.phase === 'serve') {
    state.serveTimer -= step
    if (state.serveTimer > 0) return state
    state.phase = 'playing'
    state.serveTimer = 0
    return state
  }
  moveBall(state, step, random)
  return state
}

export function hit(button, x, y) {
  return x >= button.x && x <= button.x + button.w && y >= button.y && y <= button.y + button.h
}

// What a key does. Returns null for keys the game ignores.
export function keyAction(code, key = '') {
  switch (code) {
    case 'KeyW': return { hold: 'left', dir: -1 }
    case 'KeyS': return { hold: 'left', dir: 1 }
    case 'ArrowUp': return { hold: 'right', dir: -1 }
    case 'ArrowDown': return { hold: 'right', dir: 1 }
    case 'KeyP': case 'Escape': return { command: 'pause' }
    case 'KeyM': return { command: 'mute' }
    case 'Space': case 'Enter': case 'NumpadEnter': return { command: 'go' }
    case 'Digit1': case 'Numpad1': return { command: '1p' }
    case 'Digit2': case 'Numpad2': return { command: '2p' }
    default:
      // Fallback for keyboards/browsers that do not report `code`.
      if (!code && key) {
        const named = { w: 'KeyW', s: 'KeyS', p: 'KeyP', m: 'KeyM', ' ': 'Space', 1: 'Digit1', 2: 'Digit2' }
        const mapped = named[key.toLowerCase()] || (['ArrowUp', 'ArrowDown', 'Escape', 'Enter'].includes(key) ? key : null)
        return mapped ? keyAction(mapped) : null
      }
      return null
  }
}

// Apply a command. Returns the sound/UI side effect name, if any ('mute').
export function command(state, name, random = Math.random) {
  if (name === 'pause') togglePause(state)
  else if (name === '1p' || name === '2p') {
    if (state.phase === 'menu' || state.phase === 'over') startMatch(state, name, random)
  } else if (name === 'go') {
    if (state.phase === 'menu') startMatch(state, '1p', random)
    else if (state.phase === 'over') startMatch(state, state.mode || '1p', random)
    else if (state.phase === 'paused') togglePause(state)
  } else if (name === 'mute') return 'mute'
  return null
}

// A tap/click at court position (x, y). Returns 'mute' or 'drag' when relevant.
export function tap(state, x, y, random = Math.random) {
  if (hit(BUTTONS.mute, x, y)) return 'mute'
  if (state.phase === 'menu') {
    if (hit(BUTTONS.onePlayer, x, y)) startMatch(state, '1p', random)
    else if (hit(BUTTONS.twoPlayers, x, y)) startMatch(state, '2p', random)
    return null
  }
  if (hit(BUTTONS.pause, x, y)) { togglePause(state); return null }
  if (state.phase === 'over') { startMatch(state, state.mode || '1p', random); return null }
  if (state.phase === 'paused') { togglePause(state); return null }
  return 'drag'
}

// Which paddle a drag at court x controls. In 1-player mode the human owns the left paddle.
export function touchSide(state, x) {
  if (state.mode === '1p') return 'left'
  return x < WIDTH / 2 ? 'left' : 'right'
}

// Letterbox the court into the available CSS box, keeping its aspect ratio.
export function fitCourt(availableWidth, availableHeight, pixelRatio = 1) {
  const width = Math.max(1, Number(availableWidth) || 0)
  const height = Math.max(1, Number(availableHeight) || 0)
  const scale = Math.min(width / WIDTH, height / HEIGHT)
  const cssWidth = Math.max(1, Math.floor(WIDTH * scale))
  const cssHeight = Math.max(1, Math.floor(HEIGHT * scale))
  const ratio = pixelRatio > 0 ? pixelRatio : 1
  return {
    cssWidth,
    cssHeight,
    pixelWidth: Math.round(cssWidth * ratio),
    pixelHeight: Math.round(cssHeight * ratio),
    scale: (cssWidth / WIDTH) * ratio, // court units -> canvas pixels
  }
}

export function sideName(state, side) {
  if (state.mode === '1p') return side === 'left' ? 'You' : 'Computer'
  return side === 'left' ? 'Left player' : 'Right player'
}

export function winnerMessage(state) {
  if (!state.winner) return ''
  if (state.mode === '1p') return state.winner === 'left' ? 'You win!' : 'Computer wins!'
  return `${sideName(state, state.winner)} wins!`
}

// One line describing the game, for screen readers.
export function statusText(state) {
  const score = `${sideName(state, 'left')} ${state.score.left}, ${sideName(state, 'right')} ${state.score.right}`
  switch (state.phase) {
    case 'menu': return 'Pong. Choose 1 player or 2 players.'
    case 'paused': return `Paused. ${score}.`
    case 'over': return `${winnerMessage(state)} Final score: ${score}. Press Space or tap to play again.`
    default: return `${score}.`
  }
}
