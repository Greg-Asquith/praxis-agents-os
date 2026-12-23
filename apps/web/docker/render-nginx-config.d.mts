// apps/web/docker/render-nginx-config.d.mts

export function renderFrameSources(options: {
  apiBaseUrl: string
  artifactOrigin?: string | undefined
}): string

export function renderSecurityHeaders(options: {
  apiBaseUrl: string
  artifactOrigin?: string
  assetOrigins?: string
  httpsOnly?: boolean
}): string

export const FRAME_CONTENT_SECURITY_POLICY: string

export const FRAME_SECURITY_HEADERS: Record<string, string>

export function renderFrameSecurityHeaders(): string
