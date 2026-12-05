# Changelog

All notable changes to this project are documented here. Format loosely follows
[Keep a Changelog](https://keepachangelog.com/); this project uses semantic-ish
versioning while pre-1.0.

## [0.7.1] - 2026-12-05

### Added
- **Opt-in kept browser: `SCRAPER_BROWSER_KEEPALIVE_S`.** The Chromium tier
  launched and closed a browser for every URL, which is most of a simple page's
  cost. Set this to N > 0 and one thread keeps a browser up between URLs (each
  URL still gets its own context) and closes it after N idle seconds or a failed
  render. A kept browser renders one page at a time. Unset or 0, nothing changes.

## [0.7.0] - 2026-10-17

### Added
- **Opt-in log retention: `SCRAPER_BOTWALL_LOG_RETENTION_DAYS`.** The botwall
  audit logs (`botwall_events.jsonl`, `botwall_excluded.jsonl`,
  `botwall_excluded.log`) only ever grew. Set this to N > 0 to keep the last N
  days: the logging path trims them at most once an hour per process, streaming
  through a temp file and `os.replace` that keeps the file's permissions. Lines without a
  readable timestamp are kept, and a failed trim only logs a warning. The
  default 0 keeps everything, as before; `botwall_db.json` is never trimmed.

## [0.6.3] - 2026-10-14

### Fixed
- **"Page not found" pages returned as articles by the browser tiers.** tier_4
  and tier_5 ignored the HTTP status of the page they loaded, so a site answering
  404 (seen on bhaskarenglish.in, which serves its 404 page to some bot traffic)
  had its "404 - Page not found" page returned as a success. A 404 or 410 now
  fails the tier, as it already did in tier_2, and the cascade moves on.

## [0.6.2] - 2026-10-14

### Fixed
- **Block pages hidden behind inline images were returned as successes.** A
  bot-wall page that embeds its logo as a base64 `data:` image (e.g. Indeed's
  Cloudflare block page, ~7k chars of SVG before "You have been blocked") pushed
  the block phrase past the 600-char head scan *and* cleared the 2000-char length
  floor on image bytes alone, so a browser tier reported `OK` with the block page
  as content. The quality gates now ignore inline `data:` payloads when scanning
  and measuring (returned markdown is unchanged), and Cloudflare's WAF copy "you
  have been blocked" is a recognised wall (vendor `cloudflare`).

## [0.6.1] - 2026-10-14

### Fixed
- **camoufox geoip on fresh installs.** camoufox 0.5 swapped `geoip2` for
  `maxminddb` in its `[geoip]` extra, so tier_5 decided geoip was missing and ran
  proxied sessions without matching locale/timezone. It now asks camoufox's own
  flag, which works on 0.4 and 0.5.

### Changed
- **Newer Chrome TLS fingerprints in tier_2** (`chrome142`, `chrome145`,
  `chrome146` instead of `chrome131`, `chrome136`, `chrome142`); two-year-old
  Chrome versions are a fingerprint tell. Needs `curl_cffi>=0.15`, now the floor.
- **Security floors:** `pypdf>=6.19` (older releases have DoS CVEs on crafted
  PDFs, which this library parses from the web) and `requests>=2.33`
  (CVE-2024-35195, CVE-2024-47081, CVE-2026-25645).
- **arXiv calls no longer send the maintainer's email.** tier_1's arXiv
  User-Agent named a fixed contact address on every install; it now names the
  project URL, and `SCRAPER_ARXIV_CONTACT` adds your own address if you want one.

## [0.6.0] - 2026-10-14

### Added
- **`SCRAPER_DISABLE_CLOUDSCRAPER`** — opt-out for tier_3. Solving a JS challenge
  runs site-supplied JavaScript in js2py or Node's `vm`, neither of which is a
  security boundary; deployments that scrape URLs from untrusted users should turn
  it off and let the browser tiers clear Cloudflare. Unset = unchanged. A host whose
  learned winner was tier_3 falls through to the next tier rather than stalling,
  and `--doctor` shows tier_3 as `off` without failing the healthcheck.
- **`SCRAPER_BROWSER_BLOCK_PRIVATE`** — opt-in guard for tiers 4 and 5: every
  request and WebSocket a page makes to a loopback, private, link-local (incl.
  cloud metadata) or CGNAT address is refused, and service workers are blocked so
  they can't bypass it. Unset = unchanged (no routing is installed at all).
- **Agent-ready extras, all opt-in** (`scrape(..., state=, appendix=, query=)`,
  the same flags on `scrape_detailed`, `--state` / `--appendix` / `--query` on the
  CLI, and `state` / `appendix` / `query` in the HTTP `/scrape` body). Without them
  results, CLI JSON and HTTP JSON are unchanged: `ScrapeResult` and `ScrapeOutcome`
  keep exactly their fields. With them, results are the new subclasses
  `ScrapeResultWithExtras` / `ScrapeOutcomeWithExtras`.
  - `state` — the page's embedded JSON (Next.js `__NEXT_DATA__`, Nuxt,
    `window.__X__` globals, JSON-LD).
  - `appendix` — nav/header/footer/aside as separate markdown regions.
  - `query` → `highlights` — the passages that answer the question, each with a
    text-fragment citation link. Graded by local BM25 by default, or by TypeSafe's
    Jev model with `SCRAPER_HIGHLIGHTS_GRADER=jev` + `TYPESAFE_API_KEY` (falls back
    to BM25 on any Jev error).
- **MCP server** — `switchback-mcp` (stdio) exposes `scrape` and `search` as tools.
  Install with `switchback[mcp]`.
- **YouTube transcripts** in tier_1 (title, channel, timestamped transcript linked
  to the moment in the video). Opt in with `SCRAPER_YOUTUBE=1` plus
  `switchback[youtube]`; otherwise, or for videos with no captions, YouTube URLs
  go through the cascade as before.
  YouTube blocks most cloud IPs; a blocked request is retried once through
  `SCRAPER_EGRESS_PROXY` when one is configured. Transcript highlights cite the
  timestamp in the video.
- **Office and ebook files** (.docx, .pptx, .xlsx, .xls, .epub) converted to
  markdown in tier_2 via markitdown. Opt in with `SCRAPER_DOCUMENTS=1` plus
  `switchback[documents]`; otherwise these URLs are handled exactly as before.

The new extras are deliberately not added to `[all]`, so upgrading an existing
`[all]` install pulls no new dependencies.

## [0.5.0] - 2026-06-30

### Changed
- **Tiers renamed to plain `tier_1`…`tier_7`** (cost-ordered, contiguous) in place
  of the old mixed scheme (`tier0_apis`, `tier1_http`, `tier2_cloudscraper`,
  `tier3_browser`, `tier3b_camoufox`, `tier_residential`, `tier4_firecrawl`). The
  mapping is positional: `tier_1`=apis, `tier_2`=http, `tier_3`=cloudscraper,
  `tier_4`=browser, `tier_5`=camoufox, `tier_6`=residential, `tier_7`=firecrawl.
  **Backwards-compatible:** an existing `state/botwall_db.json` is migrated on load
  (a host's learned `winning_tier` / `tier_stats` keys are remapped to the new
  names), so routing survives the upgrade instead of re-probing from scratch.

### Added
- **Per-tier timeout knobs** — every tier now reads `SCRAPER_TIER_<N>_TIMEOUT_S`
  (seconds, `N` = 1–7). Defaults: `15` for tiers without a prior budget
  (apis/http/browser), and the existing budgets are preserved — `tier_3`=25,
  `tier_5`=45, `tier_6`=30. The previously-unconfigurable/unbounded tiers (apis,
  http, browser, **firecrawl**) are now bounded and overridable. The pre-rename
  `SCRAPER_CLOUDSCRAPER_TIMEOUT_S` / `SCRAPER_CAMOUFOX_TIMEOUT_MS` /
  `SCRAPER_RESIDENTIAL_TIMEOUT_MS` are still honored when the new var is unset.
  Note: `tier_7` (paid Firecrawl) was previously unbounded; its new `15`s default
  bounds it — raise `SCRAPER_TIER_7_TIMEOUT_S` if hard hosts get cut off (a scrape
  killed at the cap may still be billed). `SCRAPER_TIER_RETRIES_<TIER>` overrides
  follow the new names (e.g. `SCRAPER_TIER_RETRIES_TIER_4`).

## [0.4.0] - 2026-06-29

### Added
- **Configurable per-tier retries** — a tier can now re-attempt before falling
  through to the next, more capable one. `SCRAPER_TIER_RETRIES` (global, default
  `0` = off; `N` → up to `1+N` tries per tier), per-tier overrides
  `SCRAPER_TIER_RETRIES_<TIER>` (e.g. `SCRAPER_TIER_RETRIES_TIER3_BROWSER=2`), and
  `SCRAPER_TIER_RETRY_ON` (retryable failure classes; default
  `timeout,rate_limited,connection` — widen to include `botwall,http_block` behind
  a rotating residential proxy, where each retry gets a fresh IP). Retries stay
  bounded by `SCRAPER_DEADLINE_S`, and intermediate retries are traced/logged but
  **not** persisted to the botwall policy DB, so they never inflate the
  self-healing skip / `needs_egress` counters. Default `0` keeps behaviour
  unchanged. Enabling retries on the paid Firecrawl tier bills per attempt.

### Fixed
- **Quality gate rejects content shells** — the gate no longer passes a page just
  because it clears the length floor; thin "shell" pages (nav/boilerplate with no
  real article body) are now treated as a tier miss so the cascade falls through.
- **Paid last-resort budget reserve** — `SCRAPER_FIRECRAWL_FALLBACK_AFTER_S`
  (default 25s) stops starting local tiers once enough of the per-URL deadline has
  elapsed and an enabled paid tier is still ahead, so a hard host can't burn the
  whole budget before Firecrawl gets a turn.

## [0.3.0] - 2026-06-27

### Added
- **`unavailable` tier outcome** — when a tier's optional dependency is missing,
  the wrong version, or not installed yet (frozen PyPI `cloudscraper` instead of
  the 3.x stealth fork; patchright's Chromium not downloaded during an async
  cold-start install), the tier now fails fast (~0ms) with a distinct
  `unavailable` outcome carrying the exact install command, logged once per tier.
  It ranks above bot-wall in the verdict, so an environment problem is no longer
  masked as `botwall` — and a missing Tier 2 dependency no longer burns the
  per-URL solve budget before the browser tier runs.
- **`switchback --doctor`** — preflight tier-readiness check (doubles as a
  healthcheck: exit 0 when the capable tiers are ready). Reports whether
  cloudscraper is the stealth-capable 3.x fork, patchright + Chromium are
  installed, Camoufox/Node are present, and Firecrawl is configured. Built for
  cold-start deploys where the browser is installed by a background thread after
  boot.

### Docs
- README **Production / cold-start deployment** section and a `.env.example`
  Tier 2 block: install `patchright install chromium` in the post-boot step, the
  cloudscraper 3.x fork requirement, Node.js for Tier 2 concurrency, and the
  `SCRAPER_CLOUDSCRAPER_TIMEOUT_S` budget knob.

## [0.2.0] - 2026-06-25

### Added
- **Selectable output formats** — `SCRAPER_OUTPUT_FORMAT` (or per-call
  `scrape(fmt=...)`, CLI `--format`, `/scrape` `{"format": ...}`) selects the
  content shape: `markdown` (default, unchanged), `markdown_trimmed` (extra
  ad/nav/boilerplate removed), `html` (raw), or `html_selectors` (cleaned HTML
  with per-domain `drop`/`selector` applied). Default output is byte-identical;
  html-family results use a `html` JSON key instead of `markdown`.

## [0.1.0] - 2026-06-23

### Added
- **Challenge-type learning** — bot-walls are classified by vendor (Cloudflare,
  DataDome, Akamai, PerimeterX, Incapsula, Google) and counted per host in the
  botwall DB; the vendor is attached to each event and OTel span (`scrape.challenge`).
- **Metrics & reporting** — `switchback.reporting` rolls the event log + botwall DB
  into cost-savings-vs-Firecrawl, coverage, overall/per-tier/per-domain latency
  (mean/median/min/max/p50/p95), outcomes, error codes by domain, and challenges
  by domain. Exposed via `GET /metrics` and `GET /metrics/domains` (both accept
  `?minutes=N`).
- **Periodic flagging** — `python -m switchback.flags` emits a cron-friendly digest
  (domains stuck on Firecrawl, escalated to egress, most-challenged) to logs/OTel.
- **Content cache** — optional URL→result cache (`SCRAPER_CONTENT_TTL_S`, sqlite,
  off by default) short-circuits re-scrapes before any tier runs.
- **Login-session refresh** — `SCRAPER_LOGIN_HOOK` (`pkg.module:func`) refreshes a
  dead logged-in session on demand; cookies overlay every tier and persist.
- **Exponential backoff** — between-tier backoff with jitter after rate-limit /
  timeout (`SCRAPER_BACKOFF_BASE_MS` / `SCRAPER_BACKOFF_MAX_MS`, off by default).
- **Per-domain extraction prefs** — `config/extraction.json` (CSS scope selector +
  extra drops) applied automatically in the normalize step for every tier.
- **Session traces** — opt-in Playwright trace capture (`SCRAPER_TRACE_SESSION=1`)
  for browser tiers, with `GET/DELETE /traces` management endpoints.

### Changed
- Tier 2's `cloudscraper` moved from a core dependency (which pinned a git-URL
  fork PyPI can't publish) to the `cloudflare` extra; see the README for installing
  the 3.x Enhanced Edition fork for full stealth.
