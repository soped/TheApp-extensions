// Short beeps synthesised with the Web Audio API; no audio files.
export const TONES = {
  paddle: [{ frequency: 520, duration: 0.06 }],
  wall: [{ frequency: 300, duration: 0.05 }],
  point: [{ frequency: 180, duration: 0.25 }],
  win: [{ frequency: 440, duration: 0.12 }, { frequency: 660, duration: 0.12 }, { frequency: 880, duration: 0.25 }],
}

const VOLUME = 0.08

// `AudioContextClass` is injectable for tests; browsers without Web Audio stay silent.
export function createSound(AudioContextClass = globalThis.AudioContext || globalThis.webkitAudioContext) {
  let context = null
  let muted = false

  // Browsers only allow audio after a user gesture, so call this from key/pointer handlers.
  function unlock() {
    if (!AudioContextClass) return null
    if (!context) context = new AudioContextClass()
    if (context.state === 'suspended' && typeof context.resume === 'function') {
      context.resume().catch(() => {}) // a refused resume just means silence
    }
    return context
  }

  function beep(frequency, start, duration) {
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    oscillator.type = 'square'
    oscillator.frequency.setValueAtTime(frequency, start)
    gain.gain.setValueAtTime(VOLUME, start)
    gain.gain.exponentialRampToValueAtTime(0.0001, start + duration)
    oscillator.connect(gain)
    gain.connect(context.destination)
    oscillator.start(start)
    oscillator.stop(start + duration)
  }

  function play(name) {
    const tones = TONES[name]
    if (muted || !tones || !context || context.state !== 'running') return false
    let start = context.currentTime
    for (const tone of tones) {
      beep(tone.frequency, start, tone.duration)
      start += tone.duration
    }
    return true
  }

  return {
    unlock,
    play,
    toggleMute() { muted = !muted; return muted },
    get muted() { return muted },
    get available() { return Boolean(AudioContextClass) },
  }
}
