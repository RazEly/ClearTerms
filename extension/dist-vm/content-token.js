"use strict";
(() => {
  // src/config.ts
  var WEB_ORIGIN = "http://20.120.20.113";
  var BACKEND_ORIGIN = `${WEB_ORIGIN}/api`;
  var LOGIN_PATH = "/login";
  var HISTORY_URL = `${WEB_ORIGIN}/history`;
  var LOGIN_URL = `${WEB_ORIGIN}${LOGIN_PATH}`;
  var PAGE_TOKEN_KEY = "clearterms.token";
  var PAGE_EMAIL_KEY = "clearterms.email";

  // src/content-token.ts
  function relay() {
    const msg = {
      type: "AUTH_RELAY",
      token: localStorage.getItem(PAGE_TOKEN_KEY),
      email: localStorage.getItem(PAGE_EMAIL_KEY)
    };
    chrome.runtime.sendMessage(msg).catch(() => {
    });
  }
  relay();
  window.addEventListener("storage", (e) => {
    if (e.key === PAGE_TOKEN_KEY || e.key === PAGE_EMAIL_KEY || e.key === null) {
      relay();
    }
  });
  window.addEventListener("focus", relay);
})();
