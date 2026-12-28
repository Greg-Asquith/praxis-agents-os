// apps/web/src/components/html/use-frame-click.ts

import { useRef, type RefObject } from "react"

// How long a browser counts one click as the person acting.
const CLICK_LIFETIME_MS = 5_000

// Lets a widget act once for each click inside its frame, whatever it asks for.
export function useFrameClick(frameRef: RefObject<HTMLIFrameElement | null>) {
  const clickUsedAtRef = useRef(-Infinity)

  // The browser counts a click anywhere in the app, so the frame must also hold the focus.
  function hasFrameClick() {
    return document.activeElement === frameRef.current && navigator.userActivation.isActive
  }

  function takeFrameClick() {
    const now = performance.now()
    if (!hasFrameClick() || now - clickUsedAtRef.current < CLICK_LIFETIME_MS) {
      return false
    }
    clickUsedAtRef.current = now
    return true
  }

  // For a click the person made in the app, which must not count as one in the frame.
  function spendClick() {
    clickUsedAtRef.current = performance.now()
  }

  return { hasFrameClick, spendClick, takeFrameClick }
}
