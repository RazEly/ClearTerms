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
  WEB_ORIGINS,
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
  if (!WEB_ORIGINS.includes(origin)) return
  const got = await chrome.storage.local.get(CACHE_SESSIONS_KEY)
  const sessions = { ...(got[CACHE_SESSIONS_KEY] as CachedSessions | undefined) }
  if (token) {
    sessions[origin] = { token, email }
  } else {
    delete sessions[origin]
  }
  await chrome.storage.local.set({ [CACHE_SESSIONS_KEY]: sessions })
}

// A health check distinguishes an unavailable VM from a valid API response
// (including a 401), so localhost is used only when the preferred origin is
// actually down. Keep the probe short: it runs before a user-initiated action.
async function originIsAvailable(origin: string): Promise<boolean> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 3_000)
  try {
    const response = await fetch(`${backendOrigin(origin)}/health`, {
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

async function availableOrigins(): Promise<string[]> {
  const checks = await Promise.all(WEB_ORIGINS.map(async (origin) => ({
    origin,
    available: await originIsAvailable(origin),
  })))
  return checks.filter(({ available }) => available).map(({ origin }) => origin)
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
  const origins = await availableOrigins()
  const origin = origins[0]
  if (!origin) return fail('NETWORK', 'ClearTerms is unreachable on the VM and localhost.')

  const cached = await getCached(origin)
  if (!cached) return fail('NOT_LOGGED_IN', 'Log in to ClearTerms to analyze.', origin)

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab?.id) return fail('UNKNOWN', 'No active tab.')

  const scraped = await scrapeTab(tab.id)
  if (!scraped || !scraped.text.trim()) {
    return fail('NO_TEXT', "Couldn't find readable text on this page.")
  }

  let res: Response | null = null
  let responseOrigin = origin
  for (const candidate of origins) {
    const session = candidate === origin ? cached : await getCached(candidate)
    // The fallback is useful only with a session for that separate app origin.
    if (!session) continue
    try {
      const response = await fetch(`${backendOrigin(candidate)}${ANALYZE_PATH}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${session.token}`,
        },
        body: JSON.stringify({ text: scraped.text, url: scraped.url || tab.url || null }),
      })
      // A proxy/upstream failure means the origin became unavailable after its
      // health probe, so continue to localhost when it is available.
      if ([502, 503, 504].includes(response.status) && candidate !== origins.at(-1)) continue
      res = response
      responseOrigin = candidate
      break
    } catch {
      // Try the already-probed fallback origin before surfacing a network error.
    }
  }
  if (!res) return fail('NETWORK', 'ClearTerms backend is unreachable. Is it running?')

  if (res.status === 401) {
    await setCached(responseOrigin, null, null) // stale token — drop it and force re-login
    return fail('UNAUTHORIZED', 'Session expired. Please log in again.', responseOrigin)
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
    origin: responseOrigin,
  }
}

// --- auth state -----------------------------------------------------------

async function getAuthState(): Promise<AuthState> {
  const origin = (await availableOrigins())[0] ?? null
  const cached = origin ? await getCached(origin) : null
  return { loggedIn: Boolean(cached), email: cached?.email ?? null, origin }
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
