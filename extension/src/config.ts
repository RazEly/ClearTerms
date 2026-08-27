// The build injects this value from CLEARTERMS_WEB_ORIGIN. build.mjs also writes
// it to the generated manifest's host permission and content-script match, so
// the web and extension origins cannot drift apart.
declare const CLEARTERMS_WEB_ORIGIN: string

export const WEB_ORIGIN = CLEARTERMS_WEB_ORIGIN
// The frontend proxies API requests, so direct VM access needs no public
// backend port. It also leaves the private SSH-tunnel workflow working.
export const BACKEND_ORIGIN = `${WEB_ORIGIN}/api`

export const LOGIN_PATH = '/login'
export const ANALYZE_PATH = '/analyze'
export const HISTORY_URL = `${WEB_ORIGIN}/history`
export const LOGIN_URL = `${WEB_ORIGIN}${LOGIN_PATH}`

export function analysisDetailUrl(id: number): string {
  return `${WEB_ORIGIN}/analyses/${id}`
}

// Mirrors frontend/src/auth/storage.ts — the web app writes the session here and
// content-token.ts reads it back out of the page's localStorage.
export const PAGE_TOKEN_KEY = 'clearterms.token'
export const PAGE_EMAIL_KEY = 'clearterms.email'

// Keys the extension caches under in chrome.storage.local (namespaced separately
// from the page keys above to avoid confusion).
export const CACHE_TOKEN_KEY = 'ct_token'
export const CACHE_EMAIL_KEY = 'ct_email'

// Margin under the backend's max_analyze_bytes (1_000_000) so a slightly-off
// byte estimate never trips the 413.
export const MAX_ANALYZE_BYTES = 950_000
