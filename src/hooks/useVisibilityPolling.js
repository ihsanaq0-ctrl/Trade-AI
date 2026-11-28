import { useEffect, useRef } from 'react'

/**
 * Run `callback` immediately and poll every `intervalMs`, automatically pausing
 * while the browser tab is hidden (`document.hidden`) and refreshing on focus.
 */
export function useVisibilityPolling(callback, intervalMs, enabled = true) {
  const savedCallback = useRef(callback)

  useEffect(() => {
    savedCallback.current = callback
  }, [callback])

  useEffect(() => {
    if (!enabled) return

    const runIfVisible = () => {
      if (typeof document === 'undefined' || !document.hidden) {
        savedCallback.current()
      }
    }

    runIfVisible()
    const timer = setInterval(runIfVisible, intervalMs)

    const handleVisibilityChange = () => {
      if (!document.hidden) {
        savedCallback.current()
      }
    }

    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [intervalMs, enabled])
}
