# Gemini prompt — ClearTerms A3 poster

Paste everything below the line into Gemini (Canvas / image-and-layout mode), together with 3–4 screenshot images of the running app.

---

You are a graphic designer producing an **academic project poster**. Produce a single-page **A3 poster (297 × 420 mm, portrait)** for a university software project, exported as **PDF at 300 dpi with no crop marks and no bleed**. All text in English.

## Hard constraints (the grader rejects the poster otherwise)

1. Exactly **one page**, A3 portrait, PDF.
2. **Not crowded.** This is the single most common failure. Target **250–350 words of body text on the whole poster**. Generous white space, at least 15 mm outer margins, clear visual hierarchy. If content does not fit comfortably, cut words — never shrink type or margins.
3. **Accessible typography and color.** Body text ≥ 20 pt at A3 size, headings ≥ 36 pt, poster title ≥ 60 pt. Sans-serif throughout (Inter, Source Sans, Lato or similar). Every text/background pair must pass **WCAG AA contrast (≥ 4.5:1)**; large headings ≥ 3:1. Never encode meaning in color alone — pair every color with an icon, label, or shape. Choose a palette that is legible to viewers with deuteranopia/protanopia (avoid red-vs-green as the only distinction).
4. Must include a **system architecture diagram**. It is the visual centerpiece.
5. Must include **3–4 product screenshots** (I supply the images; place them in clearly framed slots with one-line captions).
6. Must show the **team names** and the **repository URL**.

## The project

**Name:** ClearTerms
**Tagline:** Know what you agreed to.

**One-line description:** A Chrome extension and web app that read a website's Terms of Service with an LLM, flag the clauses that are worse than normal, and give you a plain-language thumbs up or thumbs down.

**The problem:** Nobody reads Terms of Service. They are long, written in legal language, and the one clause that matters — the site can sell your data, you waive your right to sue, they take a licence to everything you upload — is buried in the middle of 8,000 words.

**What ClearTerms does:** You open the Chrome extension on a signup page. It finds the terms document (either the page itself, or the "I agree to <terms>" link on the form), sends the raw text to the backend, and shows a verdict: 👍 nothing unusual, or 👎 with a link into the web app for a per-clause breakdown in plain English.

**The six clause categories every document is scored against** (each scored 0 = absent, 1 = standard, 2 = aggressive):

| Category | What it catches |
|---|---|
| Data Harvesting | what they collect and who they sell or share it with |
| Content Grab | the licence they take over what you upload |
| Arbitration | waiving your right to sue or join a class action |
| Accountability | how far they limit their own liability |
| Changes | can they rewrite the terms unilaterally |
| Exit Terms | how hard it is to cancel, auto-renewal, what happens to your data |

**The key design idea — "analyze once, filter per user":** A document is analyzed one time and cached under a hash of its normalized text. Every category is always scored, regardless of who asked. Each user keeps a checklist of the categories they personally care about, and their thumbs up/down is computed *at read time* from the cached scores filtered by that checklist. So one analysis serves every user and every future visit, changing your preferences is instant and never re-runs the model, and re-enabling a category retroactively reveals it in documents already analyzed.

**Fair scheduling:** LLM analysis is slow, so requests go through a bounded priority queue where a job's rank is `(number of jobs you already have in flight) × α + arrival order`. First-come ordering with an ageing term: one user cannot monopolize the model, and no one starves behind a stream of newcomers. Cache hits skip the queue entirely.

**Grounded output:** Every clause the model flags must quote verbatim evidence from the source document; unsupported findings are discarded before the score is stored.

**Also in the web app:** analysis history (verdicts recomputed live against your current checklist), a community forum with posts, comments, votes and anonymous posting, direct messages, and notifications.

**Tech stack:** FastAPI · SQLAlchemy 2.0 async + asyncpg · PostgreSQL 16 · Alembic · Pydantic v2 · PydanticAI + Ollama (qwen2.5) · React + TypeScript + Vite + Mantine + TanStack Query · Chrome Extension Manifest V3 · Docker Compose · GitHub Actions CI

**Team:** Noam Akkerman · Ilai Raz · Liad Livneh
**Repository:** https://github.com/razilai/ClearTerms

## Required layout

Use a clear top-to-bottom reading order. Roughly:

**Header band (top ~12%)** — poster title "ClearTerms" very large, tagline beneath it in one line, and a small line with the team names + repo URL (a QR code to the repo URL is welcome if you can render one; otherwise print the URL).

**Row 1 — The problem (left, ~40% width) / What it does (right, ~60%)**
Left: two or three short sentences on the problem. Right: the three-step user story as three numbered steps with icons — *1. Open the extension on any signup page → 2. It finds and sends the terms → 3. You get 👍 or 👎 plus a plain-English breakdown.* Include one screenshot slot here (the extension popup showing a verdict).

**Row 2 — Architecture diagram (full width, the largest single element, ~30% of poster height)**
Draw a left-to-right flow with clearly labelled boxes and arrows:

```
[Chrome Extension MV3]  --raw text + URL-->  [FastAPI backend]
   (detect + scrape,                            |
    thin, no logic)                             |-- normalize + hash --> [Cache lookup]
                                                |                            |
[React web app] --JWT/REST--> [FastAPI backend] |                       hit -/  \- miss
   (history, preferences,                       |                                 |
    forum, messages)                            |                          [Priority queue]
                                                |                                 |
                                                |                          [LLM agent
                                                |                           PydanticAI + Ollama]
                                                |                           chunk -> classify
                                                |                           -> verbatim-evidence
                                                |                              check
                                                |                                 |
                                                |<---- cached category scores ----+
                                                |
                                       [User preference filter]
                                                |
                                          👍 / 👎 verdict
                                                |
                                       [PostgreSQL: users, documents,
                                        analyses, history, forum, messages]
```

Render this as a proper designed diagram, not ASCII: rounded boxes, consistent stroke weight, arrows with short labels on them, and three visually distinct groupings — **client** (extension + web app), **backend** (API, cache, queue, agent), **data** (PostgreSQL). Label the groups. Call out the cache-hit shortcut arrow visually, because it is the point of the design. Every box label ≥ 18 pt.

**Row 3 — Screenshots (full width)**
A row of 2–3 framed screenshot slots with a one-line caption each: the analysis report with per-clause breakdown, the preference checklist, and the history page. Use thin borders and consistent aspect ratios.

**Row 4 — Two short side-by-side blocks**
Left: "Analyze once, filter per user" — three bullets, max 12 words each.
Right: "Engineering highlights" — three bullets: fair priority queue with ageing; verbatim-evidence grounding; async FastAPI + Postgres, tested against a real database in containers.

**Footer strip** — the tech stack as a single row of small, evenly spaced text chips, plus the repo URL again.

## Style direction

Calm, editorial, high-contrast. Think a clean product one-pager, not a conference poster crammed with dense paragraphs. One accent color used sparingly for emphasis and diagram highlights, one neutral dark for text, generous white or very light background. Verdict states use a green/red pair **plus** the 👍/👎 glyphs and the words "Standard" / "Aggressive", so the meaning survives without color.

Before you finish, verify against this checklist and state the result for each: (a) one A3 portrait page, (b) total body copy under 350 words, (c) every text/background pair ≥ 4.5:1 contrast, (d) no meaning conveyed by color alone, (e) architecture diagram present and largest element, (f) screenshots placed with captions, (g) team names and repo URL visible.
