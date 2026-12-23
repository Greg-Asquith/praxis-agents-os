// apps/web/src/lib/widget-links.ts

export type WidgetLink = { kind: "app"; path: string } | { kind: "external"; url: string }

// The only app pages a widget can open. Matches WIDGET_LINK_SECTIONS in the API's widget checks.
export const WIDGET_LINK_SECTIONS = [
  "agents",
  "artifacts",
  "conversations",
  "files",
  "integrations",
  "knowledge",
  "memories",
  "schedules",
  "skills",
]
const APP_PATH = new RegExp(`^/(?:${WIDGET_LINK_SECTIONS.join("|")})(?:/[A-Za-z0-9_-]+)?$`)
const MAX_HREF_LENGTH = 2048

// Where a widget's link goes, or null for anywhere it may not go. A script can write any href.
export function resolveWidgetLink(href: string): WidgetLink | null {
  if (href.length > MAX_HREF_LENGTH) {
    return null
  }
  if (APP_PATH.test(href)) {
    return { kind: "app", path: href }
  }
  // Without a base, a relative or protocol-relative address doesn't parse.
  const url = URL.canParse(href) ? new URL(href) : null
  if (url?.protocol !== "https:" || url.username || url.password) {
    return null
  }
  return { kind: "external", url: url.href }
}
