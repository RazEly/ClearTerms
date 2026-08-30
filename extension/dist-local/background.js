"use strict";
(() => {
  // src/config.ts
  var WEB_ORIGIN = "http://localhost:5173";
  function backendOrigin(webOrigin) {
    return `${webOrigin}/api`;
  }
  var ANALYZE_PATH = "/analyze";
  var CACHE_SESSIONS_KEY = "ct_sessions";

  // src/background.ts
  async function getCached(origin) {
    const got = await chrome.storage.local.get(CACHE_SESSIONS_KEY);
    const sessions = got[CACHE_SESSIONS_KEY];
    const session = sessions?.[origin];
    if (!session?.token) return null;
    return {
      token: session.token,
      email: session.email ?? null
    };
  }
  async function setCached(origin, token, email) {
    if (origin !== WEB_ORIGIN) return;
    const got = await chrome.storage.local.get(CACHE_SESSIONS_KEY);
    const sessions = { ...got[CACHE_SESSIONS_KEY] };
    if (token) {
      sessions[origin] = { token, email };
    } else {
      delete sessions[origin];
    }
    await chrome.storage.local.set({ [CACHE_SESSIONS_KEY]: sessions });
  }
  async function originIsAvailable(origin) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3e3);
    try {
      const response = await fetch(`${backendOrigin(origin)}/ready`, {
        cache: "no-store",
        signal: controller.signal
      });
      return response.ok;
    } catch {
      return false;
    } finally {
      clearTimeout(timeout);
    }
  }
  async function ensureDetector(tabId) {
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ["content-detector.js"]
      });
      return true;
    } catch {
      return false;
    }
  }
  async function detectActiveTab() {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id || !await ensureDetector(tab.id)) {
      return { injectable: false, source: null };
    }
    try {
      return await chrome.tabs.sendMessage(tab.id, {
        type: "DETECT_TOS"
      });
    } catch {
      return { injectable: false, source: null };
    }
  }
  async function scrapeTab(tabId) {
    await ensureDetector(tabId);
    try {
      return await chrome.tabs.sendMessage(tabId, {
        type: "SCRAPE_TOS"
      });
    } catch {
      try {
        const [res] = await chrome.scripting.executeScript({
          target: { tabId },
          func: () => document.body?.innerText ?? ""
        });
        const text = res?.result?.trim() ?? "";
        return { text, url: "", truncated: false };
      } catch {
        return null;
      }
    }
  }
  function fail(error, message, origin) {
    return origin ? { ok: false, error, message, origin } : { ok: false, error, message };
  }
  async function analyzeActiveTab() {
    const origin = WEB_ORIGIN;
    if (!await originIsAvailable(origin)) {
      return fail("NETWORK", "The configured ClearTerms server is unavailable.", origin);
    }
    const cached = await getCached(origin);
    if (!cached) return fail("NOT_LOGGED_IN", "Log in to ClearTerms to analyze.", origin);
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) return fail("UNKNOWN", "No active tab.");
    const scraped = await scrapeTab(tab.id);
    if (!scraped || !scraped.text.trim()) {
      return fail("NO_TEXT", "Couldn't find readable text on this page.");
    }
    let res;
    try {
      res = await fetch(`${backendOrigin(origin)}${ANALYZE_PATH}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${cached.token}`
        },
        body: JSON.stringify({ text: scraped.text, url: scraped.url || tab.url || null })
      });
    } catch {
      return fail("NETWORK", "The configured ClearTerms server is unavailable.", origin);
    }
    if (res.status === 401) {
      await setCached(origin, null, null);
      return fail("UNAUTHORIZED", "Session expired. Please log in again.", origin);
    }
    if (res.status === 413) {
      return fail("TOO_LARGE", "This document is too large to analyze.");
    }
    if (!res.ok) {
      return fail("UNKNOWN", `Analysis failed (${res.status}).`);
    }
    const data = await res.json();
    return {
      ok: true,
      verdict: data.verdict,
      analysisId: data.analysis_id,
      truncated: scraped.truncated,
      origin
    };
  }
  async function getAuthState() {
    const available = await originIsAvailable(WEB_ORIGIN);
    const cached = available ? await getCached(WEB_ORIGIN) : null;
    return { loggedIn: Boolean(cached), email: cached?.email ?? null, origin: WEB_ORIGIN, available };
  }
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    switch (msg.type) {
      case "AUTH_RELAY":
        void setCached(msg.origin, msg.token, msg.email);
        return;
      case "GET_AUTH_STATE":
        getAuthState().then(sendResponse);
        return true;
      case "DETECT_ACTIVE_TAB":
        detectActiveTab().then(sendResponse);
        return true;
      case "ANALYZE_ACTIVE_TAB":
        analyzeActiveTab().then(sendResponse);
        return true;
      default:
        return;
    }
  });
})();
