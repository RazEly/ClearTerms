# ClearTerms Chrome extension

Thin MV3 extension: auto-detects Terms-of-Service pages, and on **Analyze**
scrapes the page text and POSTs it to the ClearTerms backend `POST /analyze` —
the result lands in your web-app history just like a pasted TOS.

It has no login of its own. It reads the session the web app stores in
`localStorage`, so you must be logged into the ClearTerms web app for Analyze to
work; otherwise the popup shows a **Log in** button that opens the web app.

## Architecture

- `src/background.ts` — service worker. The **only** context that calls the
  backend: MV3 background `fetch` bypasses CORS for `host_permissions` origins,
  so no backend CORS config is needed. Keeps all state in `chrome.storage.local`
  (the worker is ephemeral).
- `src/content-token.ts` — runs only on the web-app origin; reads the JWT from
  the page `localStorage` and relays it to the worker.
- `src/content-detector.ts` — runs on every page. Detects either (a) the page
  itself is a TOS, or (b) an "I agree to <terms>" checkbox whose label links to a
  **same-origin** terms doc. In case (b), Analyze fetches + parses those linked
  docs (via `DOMParser`, no extra permission) instead of scraping the page.
  Cross-origin agreement links are skipped.
- `src/popup.ts` — UI: logged-out / idle / analyzing / result / error.

## Choose and load an extension

The repository includes two ready-to-load, **tracked** unpacked extensions. A
fresh GitHub clone can load either one; Node.js and `npm` are not required just
to use the extension.

In Chrome, open `chrome://extensions`, enable **Developer mode**, select **Load
unpacked**, then choose exactly one directory:

- `extension/dist-vm` — use this when the app is running on the public VM at
  `http://20.120.20.113`.
- `extension/dist-local` — use this when the app is running on this computer at
  `http://localhost:5173`.

The two extensions have separate permissions and never fall back to one another.
That is intentional: a reachable server is not necessarily the server whose
account, history, and analysis data you mean to use. Remove or disable the
other unpacked extension if you have previously loaded it, to avoid duplicate
toolbar icons.

For an SSH-tunnel deployment, load the local extension only when the tunnel is
bound to `localhost:5173`. Do not run a local ClearTerms stack on that port at
the same time: Chrome cannot distinguish two applications with the same origin.

## Rebuild the artifacts (maintainers)

The two directories above are release artifacts and must be committed whenever
extension source changes.

```bash
cd extension
npm install
npm run build                 # rebuilds dist-vm and dist-local
npm run typecheck
```

During development, rebuild one target at a time with `npm run build:vm` or
`npm run build:local`; use the corresponding `watch:vm` or `watch:local`
command for watch mode. Reload that unpacked extension in Chrome after a
rebuild.

The VM artifact can target a replacement public HTTP VM:

```bash
CLEARTERMS_VM_WEB_ORIGIN=http://203.0.113.10 npm run build:vm
```

`CLEARTERMS_VM_WEB_ORIGIN` must be an origin-only HTTP URL (no path, query, or
credentials). The API is reached through the web app's `/api` proxy, so port
8000 is never needed by the extension.
