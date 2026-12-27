// apps/web/src/hooks/use-near-viewport.ts

import { useEffect, useRef, useState } from "react"

// Reports once the element is within a screen of view, so costly content loads late.
export function useNearViewport<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [isNear, setIsNear] = useState(false)

  useEffect(() => {
    const element = ref.current
    if (!element || isNear) {
      return
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setIsNear(true)
        }
      },
      // The app scrolls inside main, and a margin applies only to the root that scrolls.
      { root: element.closest("main"), rootMargin: "100% 0px" }
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [isNear])

  return { isNear, ref }
}
