// `build.mjs` injects exactly one origin and writes matching manifest
// permissions. VM and local are distinct unpacked extensions, so a reachable
// deployment can never silently override the one the user chose to load.
declare const __CLEARTERMS_WEB_ORIGIN__: string

export const WEB_ORIGIN = __CLEARTERMS_WEB_ORIGIN__
// The frontend proxy is the extension's only backend entry point. This keeps
// the FastAPI port private in both local and public deployments.
export function backendOrigin(webOrigin: string): string {
  return `${webOrigin}/api`
}

export const LOGIN_PATH = '/login'
export const ANALYZE_PATH = '/analyze'
export function historyUrl(webOrigin: string): string {
  return `${webOrigin}/history`
}

export function loginUrl(webOrigin: string): string {
  return `${webOrigin}${LOGIN_PATH}`
}

export function analysisDetailUrl(webOrigin: string, id: number): string {
  return `${webOrigin}/analyses/${id}`
}

// Mirrors frontend/src/auth/storage.ts — the web app writes the session here and
// content-token.ts reads it back out of the page's localStorage.
export const PAGE_TOKEN_KEY = 'clearterms.token'
export const PAGE_EMAIL_KEY = 'clearterms.email'

// Per-origin sessions cached under chrome.storage.local. The VM and localhost
// have separate localStorage and may sign JWTs with different secrets.
export const CACHE_SESSIONS_KEY = 'ct_sessions'

// Margin under the backend's max_analyze_bytes (1_000_000) so a slightly-off
// byte estimate never trips the 413.
export const MAX_ANALYZE_BYTES = 950_000
