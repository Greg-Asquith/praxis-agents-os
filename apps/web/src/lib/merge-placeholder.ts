// apps/web/src/lib/merge-placeholder.ts

// Mail merge placeholders, {{column}} or {{column|fallback}}, matched as the
// server's services/mail_merge/render.py matches them.
export const MERGE_PLACEHOLDER = /\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\|([^{}]*))?\}\}/g
export const MERGE_COLUMN = /^[A-Za-z_][A-Za-z0-9_]*$/
