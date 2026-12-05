"""Tier 3 — stealth headless browser (patchright).

Renders JS-heavy SPAs. patchright is a hardened Playwright fork that evades the
common automation fingerprints. Tries domcontentloaded first, then networkidle
if the DOM is suspiciously small (lazy/JS content).

SCRAPER_BROWSER_KEEPALIVE_S keeps one browser up between URLs (see below).

Future: browser-harness mode to drive the user's logged-in Chrome over CDP for
auth-walled pages (set BU_CDP_URL).
"""
from __future__ import annotations

import os
import queue
import threading
from concurrent.futures import Future

from . import _browser
from .. import session_cache, session_trace
from ..concurrency import browser_slot
from ..egress import playwright_proxy, add_wire_bytes
from ..normalize import html_to_markdown
from ..policy.gates import Unavailable, check

NAME = "tier_4"
PAID = False

# Per-tier navigation timeout (seconds); override with SCRAPER_TIER_4_TIMEOUT_S.
_TIMEOUT_S = float(os.getenv("SCRAPER_TIER_4_TIMEOUT_S", "15"))

# Install hint surfaced when patchright or its Chromium isn't ready — notably
# during an async cold-start install (the browser binary lands after boot).
_INSTALL_HINT = 'pip install "switchback[browser]" && patchright install chromium'


def available() -> tuple[bool, str]:
    """Whether patchright is importable *and* its Chromium is downloaded.
    Returns (ok, detail). On a cold start where the browser is installed by a
    background thread, this flips to True once that finishes. Used by `fetch`
    (clear `unavailable` reason instead of a buried launch error) and by
    `switchback doctor`."""
    try:
        from patchright.sync_api import sync_playwright
    except ImportError:
        return False, f"patchright not installed — {_INSTALL_HINT}"
    try:
        with sync_playwright() as p:
            exe = p.chromium.executable_path
    except Exception as e:  # pragma: no cover — driver start is environment-specific
        return False, f"patchright driver error: {e}"
    if not exe or not os.path.exists(exe):
        return False, f"patchright Chromium not installed — {_INSTALL_HINT}"
    return True, "patchright + Chromium ready"


def _keepalive_s() -> float:
    """Seconds an idle Chromium stays up for the next URL (SCRAPER_BROWSER_KEEPALIVE_S).
    0, the default, launches and closes a browser per URL."""
    try:
        return max(0.0, float(os.getenv("SCRAPER_BROWSER_KEEPALIVE_S") or 0))
    except ValueError:
        return 0.0


def _launch(p, proxy=None):
    try:
        return p.chromium.launch(headless=True, proxy=proxy)
    except Exception as e:
        # Chromium not downloaded yet (cold-start window) reads as a launch
        # error; surface it as unavailable + the fix, not a generic failure.
        msg = str(e)
        if "Executable doesn't exist" in msg or "patchright install" in msg:
            raise Unavailable(
                f"patchright Chromium not installed — {_INSTALL_HINT}")
        raise


def _render(browser, url: str, timeout_ms: int, proxy=None) -> tuple[str, int]:
    """One URL in its own context: (markdown, wire bytes). `proxy` is for a kept
    browser, which is launched without one and takes it per context."""
    ctx = None
    try:
        # No user_agent override: patchright ships a real, internally
        # consistent Chromium fingerprint; overriding the UA desyncs it from
        # the engine version / client hints and defeats the stealth fork.
        opts = _browser.context_options()
        if proxy:
            opts["proxy"] = proxy
        ctx = browser.new_context(**opts)
        _browser.block_private_networks(ctx)
        session_trace.start(ctx, url)
        auth = session_cache.browser_cookies(url)
        if auth:
            ctx.add_cookies(auth)
        page = ctx.new_page()
        responses: list = []
        page.on("response", lambda resp: responses.append(resp))
        _browser.raise_if_missing(page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded"))
        html = page.content()
        if len(html) < 5000:
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            html = page.content()
        # A JS bot-manager (Akamai/Imperva/…) may serve a sensor interstitial
        # first; settle + reload once to get the real page on an acceptable IP.
        if _browser.looks_blocked(html, page.url or url):
            html = _browser.reload_through_challenge(page, url, timeout_ms)
        return html_to_markdown(html, base_url=page.url or url), _browser.response_bytes(responses)
    finally:
        if ctx is not None:
            session_trace.stop(ctx, url)
            ctx.close()


# --- Kept browser (SCRAPER_BROWSER_KEEPALIVE_S > 0) -----------------------------
# Launching Chromium is most of a simple page's cost, so one thread keeps a
# browser up between URLs and closes it once idle. One thread, because sync
# Playwright objects only work on the thread that made them; so a kept browser
# renders one page at a time whatever SCRAPER_BROWSER_CONCURRENCY says.
_jobs: queue.Queue = queue.Queue()
_worker_lock = threading.Lock()
_worker: threading.Thread | None = None


def _stop(pw, browser) -> None:
    for closer in (getattr(browser, "close", None), getattr(pw, "stop", None)):
        try:
            if closer:
                closer()
        except Exception:
            pass


def _worker_loop() -> None:
    from patchright.sync_api import sync_playwright
    pw = browser = None
    while True:
        try:
            job = _jobs.get(timeout=_keepalive_s() or 1) if pw else _jobs.get()
        except queue.Empty:
            _stop(pw, browser)  # idle: give the memory back
            pw = browser = None
            continue
        done, url, timeout_ms, proxy = job
        try:
            if browser is None or not browser.is_connected():
                _stop(pw, browser)
                pw = browser = None
                pw = sync_playwright().start()
                browser = _launch(pw)
            done.set_result(_render(browser, url, timeout_ms, proxy))
        except BaseException as e:
            done.set_exception(e)
            _stop(pw, browser)  # a failed render may leave a sick browser: start clean
            pw = browser = None


def _render_kept(url: str, timeout_ms: int, proxy) -> tuple[str, int]:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_worker_loop, name="switchback-tier-4", daemon=True)
            _worker.start()
    done: Future = Future()
    _jobs.put((done, url, timeout_ms, proxy))
    return done.result()


def fetch(url: str, timeout_ms: int = int(_TIMEOUT_S * 1000)) -> str:
    try:
        from patchright.sync_api import sync_playwright
    except ImportError:
        raise Unavailable(f"patchright not installed — {_INSTALL_HINT}")
    with browser_slot(NAME):
        if _keepalive_s():
            md, wire = _render_kept(url, timeout_ms, playwright_proxy())
        else:
            with sync_playwright() as p:
                browser = _launch(p, playwright_proxy())
                try:
                    md, wire = _render(browser, url, timeout_ms)
                finally:
                    browser.close()
    add_wire_bytes(wire)
    return check(url, md)
