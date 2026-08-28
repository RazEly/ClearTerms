"use strict";
(() => {
  // src/config.ts
  var WEB_ORIGIN = "http://20.120.20.113";
  var BACKEND_ORIGIN = `${WEB_ORIGIN}/api`;
  var LOGIN_PATH = "/login";
  var HISTORY_URL = `${WEB_ORIGIN}/history`;
  var LOGIN_URL = `${WEB_ORIGIN}${LOGIN_PATH}`;
  function analysisDetailUrl(id) {
    return `${WEB_ORIGIN}/analyses/${id}`;
  }

  // src/popup.ts
  var root = document.getElementById("root");
  var emailEl = document.getElementById("email");
  function send(msg) {
    return chrome.runtime.sendMessage(msg);
  }
  function clear() {
    root.replaceChildren();
    emailEl.textContent = "";
  }
  function el(tag, props = {}, children = []) {
    const node = Object.assign(document.createElement(tag), props);
    for (const c of children) node.append(c);
    return node;
  }
  function openTab(url) {
    void chrome.tabs.create({ url });
    window.close();
  }
  function renderLoggedOut(note) {
    clear();
    const btn = el("button", { className: "btn-primary", textContent: "Log in" });
    btn.addEventListener("click", () => openTab(LOGIN_URL));
    root.append(
      el("p", { className: "muted", textContent: note ?? "Log in to ClearTerms to analyze this page." }),
      btn
    );
  }
  function renderIdle(email, detect) {
    clear();
    emailEl.textContent = email ?? "";
    if (!detect.injectable) {
      root.append(el("p", { className: "muted", textContent: "Can't analyze this page." }));
      return;
    }
    const status = detect.source === "agreement" ? "Agreement checkbox detected \u2014 analyze the linked terms." : detect.source === "page" ? "Terms of Service detected on this page." : "No terms detected \u2014 you can still analyze.";
    const label = detect.source === "agreement" ? "Analyze linked terms" : "Analyze full page";
    const btn = el("button", { className: "btn-primary", textContent: label });
    btn.addEventListener("click", () => void runAnalyze());
    root.append(el("p", { className: "status", textContent: status }), btn);
  }
  function renderAnalyzing() {
    clear();
    root.append(
      el("div", { className: "verdict" }, [el("span", { className: "spinner" }), "Analyzing\u2026"])
    );
  }
  function verdictClass(verdict) {
    const v = verdict.toLowerCase();
    if (v.includes("down") || v.includes("reject") || v.includes("avoid")) return "red";
    if (v.includes("up") || v.includes("ok") || v.includes("accept") || v.includes("clear")) return "green";
    return "yellow";
  }
  function renderResult(res) {
    clear();
    const links = el("div", { className: "links" });
    const detail = el("a", { textContent: "View full analysis \u2192", href: "#" });
    detail.addEventListener("click", (e) => {
      e.preventDefault();
      openTab(analysisDetailUrl(res.analysisId));
    });
    const history = el("a", { textContent: "Open history", href: "#" });
    history.addEventListener("click", (e) => {
      e.preventDefault();
      openTab(HISTORY_URL);
    });
    links.append(detail, history);
    root.append(
      el("div", { className: "verdict" }, [
        el("span", { className: `dot ${verdictClass(res.verdict)}` }),
        res.verdict
      ]),
      links
    );
    if (res.truncated) {
      root.append(
        el("p", { className: "muted", textContent: "Page was long; analyzed the first part." })
      );
    }
  }
  function renderError(res) {
    if (res.error === "NOT_LOGGED_IN" || res.error === "UNAUTHORIZED") {
      renderLoggedOut(res.message);
      return;
    }
    clear();
    const retry = el("button", { className: "btn-secondary", textContent: "Try again" });
    retry.addEventListener("click", () => void runAnalyze());
    root.append(el("p", { className: "error", textContent: res.message }), retry);
  }
  async function runAnalyze() {
    renderAnalyzing();
    const res = await send({ type: "ANALYZE_ACTIVE_TAB" });
    if (res.ok) renderResult(res);
    else renderError(res);
  }
  async function init() {
    const state = await send({ type: "GET_AUTH_STATE" });
    if (!state.loggedIn) {
      renderLoggedOut();
      return;
    }
    const detect = await send({ type: "DETECT_ACTIVE_TAB" });
    renderIdle(state.email, detect);
  }
  void init();
})();
