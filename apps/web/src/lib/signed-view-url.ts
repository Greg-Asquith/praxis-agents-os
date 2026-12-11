// apps/web/src/lib/signed-view-url.ts

export type SignedViewUrl = { url: string; expires_at: string }

// One fresh URL per mount: nothing is kept after unmount, and nothing refetches while mounted.
export const signedViewUrlQueryDefaults = {
  gcTime: 0,
  staleTime: Infinity,
  refetchOnReconnect: false,
  refetchOnWindowFocus: false,
  retry: false,
} as const
