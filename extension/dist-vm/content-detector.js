"use strict";
(() => {
  // src/config.ts
  var WEB_ORIGIN = "http://20.120.20.113";
  var BACKEND_ORIGIN = `${WEB_ORIGIN}/api`;
  var LOGIN_PATH = "/login";
  var HISTORY_URL = `${WEB_ORIGIN}/history`;
  var LOGIN_URL = `${WEB_ORIGIN}${LOGIN_PATH}`;
  var MAX_ANALYZE_BYTES = 95e4;

  // src/content-detector.ts
  var agreementLinks = [];
  var URL_PATTERNS = /\/(terms|tos|terms-of-service|terms-and-conditions|terms-of-use|eula|legal|conditions|user-agreement)\b/i;
  var HEADING_PATTERNS = /terms of (service|use)|terms (and|&) conditions|end user license|user agreement|conditions of use/i;
  var LEGAL_MARKERS = [
    "you agree",
    "hereby",
    "limitation of liability",
    "governing law",
    "arbitration",
    "indemnif",
    "warrant",
    "we may",
    "terminate",
    "privacy policy",
    "intellectual property"
  ];
  function pageIsTos() {
    let score = 0;
    if (URL_PATTERNS.test(location.pathname) || HEADING_PATTERNS.test(document.title)) {
      score += 2;
    }
    for (const h of document.querySelectorAll("h1, h2")) {
      if (HEADING_PATTERNS.test(h.textContent ?? "")) {
        score += 2;
        break;
      }
    }
    const bodyText = document.body?.innerText ?? "";
    if (bodyText.split(/\s+/).length > 800) {
      const lower = bodyText.toLowerCase();
      const hits = LEGAL_MARKERS.reduce((n, m) => n + (lower.includes(m) ? 1 : 0), 0);
      if (hits >= 4) score += 1;
    }
    return score >= 2;
  }
  var AGREE_PATTERN = /\b(agree|accept|i have read|consent|acknowledge)\b/i;
  var TERMS_LINK_PATTERN = /terms|tos|conditions|eula|agreement|policy|legal/i;
  function labelFor(box) {
    if (box.id) {
      const forLabel = document.querySelector(`label[for="${CSS.escape(box.id)}"]`);
      if (forLabel) return forLabel;
    }
    const ancestorLabel = box.closest("label");
    if (ancestorLabel) return ancestorLabel;
    let el = box.parentElement;
    for (let i = 0; i < 3 && el; i++, el = el.parentElement) {
      if (el.querySelector("a[href]") && (el.textContent ?? "").trim().length > 0) return el;
    }
    return null;
  }
  function sameOrigin(href) {
    try {
      const u = new URL(href, location.href);
      if (u.protocol !== "http:" && u.protocol !== "https:") return null;
      return u.origin === location.origin ? u.href : null;
    } catch {
      return null;
    }
  }
  function findAgreementLinks() {
    const links = /* @__PURE__ */ new Set();
    for (const box of document.querySelectorAll('input[type="checkbox"]')) {
      const label = labelFor(box);
      if (!label || !AGREE_PATTERN.test(label.textContent ?? "")) continue;
      for (const a of label.querySelectorAll("a[href]")) {
        const text = `${a.textContent ?? ""} ${a.getAttribute("href") ?? ""}`;
        if (!TERMS_LINK_PATTERN.test(text)) continue;
        const href = sameOrigin(a.href);
        if (href) links.add(href);
      }
    }
    return [...links].slice(0, 3);
  }
  function runDetection() {
    agreementLinks = findAgreementLinks();
    if (pageIsTos()) return "page";
    if (agreementLinks.length > 0) return "agreement";
    return null;
  }
  var CONTENT_SELECTORS = ["main", "article", '[role="main"]', "#content", ".content", ".legal", ".terms"];
  var NOISE_SELECTORS = "script, style, noscript, nav, header, footer, aside";
  function extractLivePage() {
    for (const sel of CONTENT_SELECTORS) {
      const text = document.querySelector(sel)?.innerText?.trim();
      if (text && text.length > 200) return text;
    }
    let best = "";
    for (const el of document.querySelectorAll("div, section, article")) {
      if (el.closest("nav, header, footer, aside")) continue;
      if (el.innerText.length > best.length) best = el.innerText;
    }
    if (best.trim().length > 200) return best.trim();
    return document.body?.innerText?.trim() ?? "";
  }
  function extractParsed(doc) {
    doc.querySelectorAll(NOISE_SELECTORS).forEach((n) => n.remove());
    for (const sel of CONTENT_SELECTORS) {
      const text = doc.querySelector(sel)?.textContent?.trim();
      if (text && text.length > 200) return text;
    }
    return doc.body?.textContent?.trim() ?? "";
  }
  function normalize(text) {
    return text.replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  }
  function truncateBytes(text) {
    const encoder = new TextEncoder();
    if (encoder.encode(text).length <= MAX_ANALYZE_BYTES) return { text, truncated: false };
    let lo = 0;
    let hi = text.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (encoder.encode(text.slice(0, mid)).length <= MAX_ANALYZE_BYTES) lo = mid;
      else hi = mid - 1;
    }
    return { text: text.slice(0, lo) + "\n\n\u2026[truncated]", truncated: true };
  }
  async function scrapeAgreementLinks() {
    const parts = [];
    for (const link of agreementLinks) {
      try {
        const res = await fetch(link, { credentials: "include" });
        if (!res.ok) continue;
        const doc = new DOMParser().parseFromString(await res.text(), "text/html");
        const text = extractParsed(doc);
        if (text.length > 200) parts.push(text);
      } catch {
      }
    }
    return { text: parts.join("\n\n---\n\n"), url: agreementLinks[0] ?? location.href };
  }
  async function scrape() {
    const raw = agreementLinks.length > 0 ? await scrapeAgreementLinks() : { text: extractLivePage(), url: location.href };
    const { text, truncated } = truncateBytes(normalize(raw.text));
    return { text, url: raw.url, truncated };
  }
  if (!window.__ct_detector_loaded) {
    window.__ct_detector_loaded = true;
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (msg.type === "DETECT_TOS") {
        const result = { injectable: true, source: runDetection() };
        sendResponse(result);
        return;
      }
      if (msg.type === "SCRAPE_TOS") {
        scrape().then(sendResponse);
        return true;
      }
      return;
    });
  }
})();
