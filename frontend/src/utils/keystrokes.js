function summarize(values) {
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length
  return [mean, Math.sqrt(variance)]
}

export function createKeystrokeCapture(now = () => performance.now()) {
  const strokes = []
  const active = new Map()
  let observedInputs = 0
  let invalid = false

  function reset() {
    strokes.length = 0
    active.clear()
    observedInputs = 0
    invalid = false
  }

  function invalidate() {
    reset()
    invalid = true
  }

  return {
    reset,
    invalidate,
    keydown(event) {
      if (invalid) return
      if (event.repeat || event.isComposing || event.key === 'Dead') {
        invalidate()
        return
      }
      if (Array.from(event.key).length !== 1 || event.metaKey ||
          ((event.ctrlKey || event.altKey) && !event.getModifierState?.('AltGraph'))) return

      if (!event.code || active.has(event.code) || strokes.length >= 72) {
        invalidate()
        return
      }
      const stroke = { down: now(), up: null }
      strokes.push(stroke)
      active.set(event.code, stroke)
    },
    keyup(event) {
      const stroke = active.get(event.code)
      if (!stroke) return
      stroke.up = now()
      active.delete(event.code)
    },
    input(length, inputType) {
      if (length === 0) {
        reset()
        return
      }
      if (invalid) return
      if ((inputType && inputType !== 'insertText') ||
          strokes.length !== observedInputs + 1 || strokes.length !== length) {
        invalidate()
        return
      }
      observedInputs++
    },
    features(length) {
      if (invalid || active.size || observedInputs < 8 ||
          observedInputs !== strokes.length || observedInputs !== length) return undefined

      const dwell = strokes.map(({ down, up }) => up - down)
      const flight = strokes.slice(1).map(({ down }, index) => down - strokes[index].up)
      const duration = Math.max(...strokes.map(({ up }) => up)) - strokes[0].down
      if (duration <= 0 || duration > 30000 || dwell.some((value) => value <= 0 || value > 5000)) {
        return undefined
      }

      const [dwellMean, dwellStd] = summarize(dwell)
      const [flightMean, flightStd] = summarize(flight)
      return {
        dwell_mean_ms: dwellMean,
        dwell_std_ms: dwellStd,
        flight_mean_ms: flightMean,
        flight_std_ms: flightStd,
        duration_ms: duration,
        keystroke_count: observedInputs,
      }
    },
  }
}
