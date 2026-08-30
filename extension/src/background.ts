// Service worker: the ONLY context allowed to call the backend. MV3 background
// fetch bypasses CORS for host_permissions origins, which is why /analyze runs
// here and never from the popup or a content script.
//
// The worker is ephemeral — Chrome evicts it between events — so it keeps NO
// state in module globals. Token, email, per-tab detection, and last result all
// live in chrome.storage.local and are re-read on each message.

import {
  ANALYZE_PATH,
  CACHE_SESSIONS_KEY,
  WEB_ORIGIN,
  backendOrigin,
} from './config'
import type {
  AnalyzeResult,
  AuthState,
  DetectResult,
  ErrorCode,
  Message,
  ScrapeResult,
} from './types'

// --- storage helpers ------------------------------------------------------

interface CachedSession {
  token: string
  email: string | null
}

type CachedSessions = Record<string, CachedSession>

async function getCached(origin: string): Promise<CachedSession | null> {
  const got = await chrome.storage.local.get(CACHE_SESSIONS_KEY)
  const sessions = got[CACHE_SESSIONS_KEY] as CachedSessions | undefined
  const session = sessions?.[origin]
  if (!session?.token) return null
  return {
    token: session.token,
    email: session.email ?? null,
  }
}

async function setCached(origin: string, token: string | null, email: string | null): Promise<void> {
  if (origin !== WEB_ORIGIN) return
  const got = await chrome.storage.local.get(CACHE_SESSIONS_KEY)
  const sessions = { ...(got[CACHE_SESSIONS_KEY] as CachedSessions | undefined) }
  if (token) {
    sessions[origin] = { token, email }
  } else {
    delete sessions[origin]
  }
  await chrome.storage.local.set({ [CACHE_SESSIONS_KEY]: sessions })
}

// Use readiness rather than liveness: /health deliberately answers while a
// dependency is recovering, but analysis needs the complete stack available.
// Keep the probe short: it runs before a user-initiated action.
async function originIsAvailable(origin: string): Promise<boolean> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 3_000)
  try {
    const response = await fetch(`${backendOrigin(origin)}/ready`, {
      cache: 'no-store',
      signal: controller.signal,
    })
    return response.ok
  } catch {
    return false
  } finally {
    clearTimeout(timeout)
  }
}

// --- on-demand injection --------------------------------------------------

// Inject the detector into the active tab. Idempotent — the content script's own
// sentinel ignores a second injection. Returns false on restricted pages
// (chrome://, Web Store, PDF viewer) where injection is not allowed.
async function ensureDetector(tabId: number): Promise<boolean> {
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ['content-detector.js'],
    })
    return true
  } catch {
    return false
  }
}

async function detectActiveTab(): Promise<DetectResult> {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id || !(await ensureDetector(tab.id))) {
    return { injectable: false, source: null }
  }
  try {
    return await chrome.tabs.sendMessage<Message, DetectResult>(tab.id, {
      type: 'DETECT_TOS',
    })
  } catch {
    return { injectable: false, source: null }
  }
}

// --- scrape (with injection fallback) -------------------------------------

async function scrapeTab(tabId: number): Promise<ScrapeResult | null> {
  await ensureDetector(tabId) // the detector is injected on demand, not static
  try {
    return await chrome.tabs.sendMessage<Message, ScrapeResult>(tabId, {
      type: 'SCRAPE_TOS',
    })
  } catch {
    // Detector unreachable (e.g. injection was blocked) — last-resort body text.
    try {
      const [res] = await chrome.scripting.executeScript({
        target: { tabId },
        func: () => document.body?.innerText ?? '',
      })
      const text = (res?.result as string | undefined)?.trim() ?? ''
      return { text, url: '', truncated: false }
    } catch {
      return null
    }
  }
}

// --- analyze --------------------------------------------------------------

function fail(error: ErrorCode, message: string, origin?: string): AnalyzeResult {
  return origin ? { ok: false, error, message, origin } : { ok: false, error, message }
}

async function analyzeActiveTab(): Promise<AnalyzeResult> {
  const origin = WEB_ORIGIN
  if (!(await originIsAvailable(origin))) {
    return fail('NETWORK', 'The configured ClearTerms server is unavailable.', origin)
  }

  const cached = await getCached(origin)
  if (!cached) return fail('NOT_LOGGED_IN', 'Log in to ClearTerms to analyze.', origin)

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) return fail('UNKNOWN', 'No active tab.')

  const scraped = await scrapeTab(tab.id)
  if (!scraped || !scraped.text.trim()) {
    return fail('NO_TEXT', "Couldn't find readable text on this page.")
  }

  let res: Response
  try {
    res = await fetch(`${backendOrigin(origin)}${ANALYZE_PATH}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${cached.token}`,
      },
      body: JSON.stringify({ text: scraped.text, url: scraped.url || tab.url || null }),
    })
  } catch {
    return fail('NETWORK', 'The configured ClearTerms server is unavailable.', origin)
  }

  if (res.status === 401) {
    await setCached(origin, null, null) // stale token — drop it and force re-login
    return fail('UNAUTHORIZED', 'Session expired. Please log in again.', origin)
  }
  if (res.status === 413) {
    return fail('TOO_LARGE', 'This document is too large to analyze.')
  }
  if (!res.ok) {
    return fail('UNKNOWN', `Analysis failed (${res.status}).`)
  }

  const data = (await res.json()) as { verdict: string; analysis_id: number }
  return {
    ok: true,
    verdict: data.verdict,
    analysisId: data.analysis_id,
    truncated: scraped.truncated,
    origin,
  }
}

// --- auth state -----------------------------------------------------------

async function getAuthState(): Promise<AuthState> {
  const available = await originIsAvailable(WEB_ORIGIN)
  const cached = available ? await getCached(WEB_ORIGIN) : null
  return { loggedIn: Boolean(cached), email: cached?.email ?? null, origin: WEB_ORIGIN, available }
}

// --- message router -------------------------------------------------------

chrome.runtime.onMessage.addListener((msg: Message, _sender, sendResponse) => {
  switch (msg.type) {
    case 'AUTH_RELAY':
      void setCached(msg.origin, msg.token, msg.email)
      return // no response needed

    case 'GET_AUTH_STATE':
      getAuthState().then(sendResponse)
      return true // async response

    case 'DETECT_ACTIVE_TAB':
      detectActiveTab().then(sendResponse)
      return true // async response

    case 'ANALYZE_ACTIVE_TAB':
      analyzeActiveTab().then(sendResponse)
      return true // async response

    default:
      return
  }
})
