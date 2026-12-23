// apps/web/docker/render-nginx-config.mjs

import { writeFileSync } from "node:fs"

function parseOrigin(value, name) {
  let url
  try {
    url = new URL(value)
  } catch {
    throw new Error(`${name} must be an absolute HTTP(S) URL.`)
  }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    throw new Error(`${name} must be an absolute HTTP(S) URL without credentials.`)
  }
  if (url.hostname.includes("*")) {
    throw new Error(`${name} must not contain a wildcard host.`)
  }
  return url.origin
}

function parseAdditionalOrigins(value) {
  if (!value?.trim()) {
    return []
  }
  return value
    .split(",")
    .map((origin, index) => parseOrigin(origin.trim(), `WEB_PUBLIC_ASSET_ORIGINS[${index}]`))
}

// The email editor and preview pages run our script in an opaque origin, load
// an email's remote images, and may only be framed by the app itself. CSP must
// arrive as a header: browsers ignore sandbox and frame-ancestors in <meta>.
export const FRAME_CONTENT_SECURITY_POLICY = [
  "sandbox allow-scripts",
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'unsafe-inline'",
  "img-src data: https: http: cid:",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'self'",
].join("; ")

export const FRAME_SECURITY_HEADERS = {
  "Cache-Control": "no-cache",
  "Content-Security-Policy": FRAME_CONTENT_SECURITY_POLICY,
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Content-Type-Options": "nosniff",
}

export function renderFrameSecurityHeaders() {
  return [
    ...Object.entries(FRAME_SECURITY_HEADERS).map(
      ([name, value]) => `add_header ${name} "${value}" always;`
    ),
    "",
  ].join("\n")
}

// The app frames only signed Artifact and File views. The paths matter as much as the origin:
// without them, a framed page could move itself to any other API address.
export function renderFrameSources({ apiBaseUrl, artifactOrigin = "" }) {
  const origins = new Set([parseOrigin(apiBaseUrl, "VITE_API_BASE_URL")])
  if (artifactOrigin.trim()) {
    origins.add(parseOrigin(artifactOrigin.trim(), "WEB_ARTIFACT_ORIGIN"))
  }
  const views = [...origins].flatMap((origin) => [
    `${origin}/artifacts/view/`,
    `${origin}/artifacts/files/`,
  ])
  return `frame-src 'self' ${views.join(" ")}`
}

export function renderSecurityHeaders({
  apiBaseUrl,
  artifactOrigin = "",
  assetOrigins = "",
  httpsOnly = false,
}) {
  const apiOrigin = parseOrigin(apiBaseUrl, "VITE_API_BASE_URL")
  const mediaOrigins = [...new Set([apiOrigin, ...parseAdditionalOrigins(assetOrigins)])]
  const csp = [
    "default-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
    "form-action 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    `connect-src 'self' ${mediaOrigins.join(" ")}`,
    renderFrameSources({ apiBaseUrl, artifactOrigin }),
    `img-src 'self' data: blob: ${mediaOrigins.join(" ")}`,
    `media-src 'self' data: blob: ${mediaOrigins.join(" ")}`,
  ].join("; ")

  return [
    `add_header Content-Security-Policy "${csp}" always;`,
    'add_header X-Content-Type-Options "nosniff" always;',
    'add_header X-Frame-Options "DENY" always;',
    'add_header Referrer-Policy "strict-origin-when-cross-origin" always;',
    ...(httpsOnly
      ? ['add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;']
      : []),
    "",
  ].join("\n")
}

function main() {
  const apiBaseUrl = process.env.VITE_API_BASE_URL
  if (!apiBaseUrl) {
    throw new Error("VITE_API_BASE_URL is required to build the web container.")
  }
  const rendered = renderSecurityHeaders({
    apiBaseUrl,
    artifactOrigin: process.env.WEB_ARTIFACT_ORIGIN,
    assetOrigins: process.env.WEB_PUBLIC_ASSET_ORIGINS,
    httpsOnly: process.env.WEB_HTTPS_ONLY === "true",
  })
  writeFileSync("/tmp/praxis-security-headers.conf", rendered)
  writeFileSync("/tmp/praxis-frame-headers.conf", renderFrameSecurityHeaders())
}

if (process.argv[1] && import.meta.url === new URL(`file://${process.argv[1]}`).href) {
  main()
}
