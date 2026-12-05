import { useState } from 'react'
import { createKeystrokeCapture } from './keystrokes.js'

export function useKeystrokeCapture() {
  const [capture] = useState(createKeystrokeCapture)

  return {
    capture,
    bindings: {
      onKeyDown: capture.keydown,
      onKeyUp: capture.keyup,
      onPaste: capture.invalidate,
      onDrop: capture.invalidate,
      onCompositionStart: capture.invalidate,
      onInput: (event) => capture.input(event.currentTarget.value.length, event.nativeEvent.inputType),
    },
  }
}
