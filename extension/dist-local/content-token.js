"use strict";
(() => {
  // src/config.ts
  var PAGE_TOKEN_KEY = "clearterms.token";
  var PAGE_EMAIL_KEY = "clearterms.email";

  // src/content-token.ts
  function relay() {
    const msg = {
      type: "AUTH_RELAY",
      origin: location.origin,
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
