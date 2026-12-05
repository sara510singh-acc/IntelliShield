import assert from 'node:assert/strict'
import test from 'node:test'
import { createKeystrokeCapture } from '../src/utils/keystrokes.js'

function fixture() {
  let time = 0
  const capture = createKeystrokeCapture(() => time)
  return {
    capture,
    down(index, at, options = {}) {
      time = at
      capture.keydown({ key: 'x', code: `Key${index}`, ...options })
      capture.input(index + 1, 'insertText')
    },
    up(index, at) {
      time = at
      capture.keyup({ code: `Key${index}` })
    },
  }
}

test('extracts dwell, signed flight, duration, and count without key identities', () => {
  const { capture, down, up } = fixture()
  down(0, 0)
  down(1, 50)
  up(0, 80)
  up(1, 130)
  for (let index = 2; index < 8; index++) {
    down(index, index * 100)
    up(index, index * 100 + 80)
  }
  const result = capture.features(8)
  assert.equal(result.dwell_mean_ms, 80)
  assert.equal(result.dwell_std_ms, 0)
  assert.equal(result.flight_mean_ms, 20)
  assert.ok(Math.abs(result.flight_std_ms - Math.sqrt(5000 / 7)) < 1e-10)
  assert.equal(result.duration_ms, 780)
  assert.equal(result.keystroke_count, 8)
  assert.equal(Object.keys(result).length, 6)
})

test('omits paste, autofill, repeats, and incomplete samples', () => {
  for (const replacement of ['insertFromPaste', 'insertReplacementText', undefined]) {
    const capture = createKeystrokeCapture()
    capture.input(8, replacement)
    assert.equal(capture.features(8), undefined)
  }
  for (const repeat of [false, true]) {
    const { capture, down, up } = fixture()
    for (let index = 0; index < 8; index++) {
      down(index, index * 100, { repeat: repeat && index === 7 })
      if (index < 7) up(index, index * 100 + 50)
    }
    assert.equal(capture.features(8), undefined)
    up(7, 750)
    assert.equal(Boolean(capture.features(8)), !repeat)
  }
})

test('clearing the field resets an invalid sample', () => {
  const { capture, down, up } = fixture()
  capture.invalidate()
  capture.input(0, 'deleteContentBackward')
  for (let index = 0; index < 8; index++) {
    down(index, index * 100)
    up(index, index * 100 + 60)
  }
  assert.equal(capture.features(8).dwell_mean_ms, 60)
  assert.equal(capture.features(9), undefined)
})
