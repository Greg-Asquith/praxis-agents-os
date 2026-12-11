// apps/web/src/components/html/signed-html-frame.tsx

import { useQuery, type QueryKey, type UseQueryOptions } from "@tanstack/react-query"

import type { SignedViewUrl } from "@/lib/signed-view-url"
import { cn } from "@/lib/utils"

// Matches the API's artifact CSP. Never add allow-same-origin: the page stays in an opaque origin.
const SIGNED_HTML_FRAME_SANDBOX =
  "allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox allow-modals"

// Frames a signed API URL so the page gets the API's CSP, not the app's. Never reload on expiry.
export function SignedHtmlFrame<TKey extends QueryKey>({
  className,
  title,
  viewUrlQuery,
}: {
  className?: string
  title: string
  viewUrlQuery: UseQueryOptions<SignedViewUrl, Error, SignedViewUrl, TKey>
}) {
  const { data, isError } = useQuery(viewUrlQuery)
  if (isError) {
    return (
      <p className={cn("text-muted-foreground rounded-lg border p-4 text-sm", className)}>
        Preview unavailable. Open it to view the page.
      </p>
    )
  }
  if (!data) {
    return <div className={cn("bg-muted/30 animate-pulse rounded-lg border", className)} />
  }
  return (
    <iframe
      className={cn("bg-background rounded-lg border", className)}
      sandbox={SIGNED_HTML_FRAME_SANDBOX}
      src={data.url}
      title={title}
    />
  )
}
