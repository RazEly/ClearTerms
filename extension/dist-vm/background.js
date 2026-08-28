"use strict";
(() => {
  // src/config.ts
  var WEB_ORIGIN = "http://20.120.20.113";
  var BACKEND_ORIGIN = `${WEB_ORIGIN}/api`;
  var LOGIN_PATH = "/login";
  var ANALYZE_PATH = "/analyze";
  var HISTORY_URL = `${WEB_ORIGIN}/history`;
  var LOGIN_URL = `${WEB_ORIGIN}${LOGIN_PATH}`;
  var CACHE_TOKEN_KEY = "ct_token";
  var CACHE_EMAIL_KEY = "ct_email";

  // src/background.ts
  async function getCached() {
    const got = await chrome.storage.local.get([CACHE_TOKEN_KEY, CACHE_EMAIL_KEY]);
    return {
      token: got[CACHE_TOKEN_KEY] ?? null,
      email: got[CACHE_EMAIL_KEY] ?? null
    };
  }
  async function setCached(token, email) {
    if (token) {
      await chrome.storage.local.set({ [CACHE_TOKEN_KEY]: token, [CACHE_EMAIL_KEY]: email });
    } else {
      await chrome.storage.local.remove([CACHE_TOKEN_KEY, CACHE_EMAIL_KEY]);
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
  function fail(error, message) {
    return { ok: false, error, message };
  }
  async function analyzeActiveTab() {
    const { token } = await getCached();
    if (!token) return fail("NOT_LOGGED_IN", "Log in to ClearTerms to analyze.");
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) return fail("UNKNOWN", "No active tab.");
    const scraped = await scrapeTab(tab.id);
    if (!scraped || !scraped.text.trim()) {
      return fail("NO_TEXT", "Couldn't find readable text on this page.");
    }
    let res;
    try {
      res = await fetch(`${BACKEND_ORIGIN}${ANALYZE_PATH}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ text: scraped.text, url: scraped.url || tab.url || null })
      });
    } catch {
      return fail("NETWORK", "ClearTerms backend is unreachable. Is it running?");
    }
    if (res.status === 401) {
      await setCached(null, null);
      return fail("UNAUTHORIZED", "Session expired. Please log in again.");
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
      truncated: scraped.truncated
    };
  }
  async function getAuthState() {
    const { token, email } = await getCached();
    return { loggedIn: Boolean(token), email };
  }
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    switch (msg.type) {
      case "AUTH_RELAY":
        void setCached(msg.token, msg.email);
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
