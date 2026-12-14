"""
Ruby AI - Browser MCP Server (Playwright, pure Python)
=====================================================
Browser-ah hands-free control panna tools:
open, read text, click, type, screenshot, links, close.

Chrome irundha adhu use pannum, illa na Playwright Chromium.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ruby_mcp_core import RubyMCPServer  # noqa: E402

WORKSPACE = Path(__file__).resolve().parent
SHOTS = WORKSPACE / "screenshots"

server = RubyMCPServer("ruby-playwright", "1.0.0")

_state: dict = {"pw": None, "browser": None, "context": None, "page": None}


def _ensure_browser(headless: bool = True):
    """Browser start pannu (already irundha adhe use pannum)."""
    if _state["page"] is not None and not _state["page"].is_closed():
        return _state["page"]

    from playwright.sync_api import sync_playwright

    if _state["pw"] is None:
        _state["pw"] = sync_playwright().start()

    if _state["browser"] is None or not _state["browser"].is_connected():
        launcher = _state["pw"].chromium
        try:
            _state["browser"] = launcher.launch(headless=headless, channel="chrome")
        except Exception:
            _state["browser"] = launcher.launch(headless=headless)

    if _state["context"] is None:
        _state["context"] = _state["browser"].new_context(
            viewport={"width": 1366, "height": 800}
        )
        _state["context"].set_default_timeout(30_000)

    _state["page"] = _state["context"].new_page()
    return _state["page"]


def _page():
    page = _state["page"]
    if page is None or page.is_closed():
        raise RuntimeError("Browser open aagala. First 'browser_open' call pannunga.")
    return page


def _visible_text(page, selector: str | None, max_chars: int) -> str:
    try:
        if selector:
            text = page.locator(selector).first.inner_text()
        else:
            text = page.inner_text("body")
    except Exception:
        text = page.content()
    text = " ".join(text.split())
    return text[:max_chars]


@server.tool()
def browser_open(url: str, headless: bool = True, wait_seconds: float = 2.0) -> str:
    """Browser open panni oru website-ah load pannu, page title + text kaattu."""
    page = _ensure_browser(headless=headless)
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(int(wait_seconds * 1000))
    return (
        f"URL: {page.url}\n"
        f"Title: {page.title()}\n---\n"
        f"{_visible_text(page, None, 3000)}"
    )


@server.tool()
def browser_goto(url: str, wait_seconds: float = 2.0) -> str:
    """Ippo irukkura browser-la adutha page-ku po."""
    page = _page()
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(int(wait_seconds * 1000))
    return f"URL: {page.url}\nTitle: {page.title()}\n---\n{_visible_text(page, None, 3000)}"


@server.tool()
def browser_read(selector: str = "", max_chars: int = 6000) -> str:
    """Ippo irukkura page text-ah padichu kaattu (selector optional)."""
    page = _page()
    body = _visible_text(page, selector or None, max(200, min(max_chars, 20000)))
    return f"URL: {page.url}\nTitle: {page.title()}\n---\n{body}"


@server.tool()
def browser_click(selector: str) -> str:
    """Page-la oru button/link-ah click pannu (CSS selector or text=...)."""
    page = _page()
    page.locator(selector).first.click()
    page.wait_for_timeout(1200)
    return f"Click pannitten: {selector}\nIppo URL: {page.url}\nTitle: {page.title()}"


@server.tool()
def browser_fill(selector: str, text: str, submit: bool = False) -> str:
    """Input box-la text type pannu (submit=True na Enter adikkum)."""
    page = _page()
    locator = page.locator(selector).first
    locator.fill(text)
    if submit:
        page.keyboard.press("Enter")
        page.wait_for_timeout(1500)
    return f"'{selector}'-la type pannitten. Ippo URL: {page.url}"


@server.tool()
def browser_press(key: str) -> str:
    """Keyboard key press pannu (Enter, Escape, PageDown, Control+A etc)."""
    page = _page()
    page.keyboard.press(key)
    page.wait_for_timeout(700)
    return f"Key press pannitten: {key}"


@server.tool()
def browser_links(limit: int = 30) -> str:
    """Page-la irukkura links-ah list pannu (text + href)."""
    page = _page()
    limit = max(1, min(limit, 100))
    items = page.eval_on_selector_all(
        "a[href]",
        "els => els.slice(0, 200).map(e => [e.innerText.trim(), e.href])",
    )
    rows = [
        f"{i + 1}. {text[:80] or '(no text)'} -> {href}"
        for i, (text, href) in enumerate(items[:limit])
    ]
    return "\n".join(rows) if rows else "Links edhuvum illa."


@server.tool()
def browser_screenshot(path: str = "", full_page: bool = True) -> str:
    """Screenshot eduthu Ruby workspace-la save pannu."""
    page = _page()
    SHOTS.mkdir(exist_ok=True)
    if not path:
        path = str(SHOTS / f"shot_{datetime.now():%Y%m%d_%H%M%S}.png")
    target = Path(path).expanduser()
    if not target.is_absolute():
        target = WORKSPACE / target
    target.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target), full_page=full_page)
    return f"Screenshot saved: {target}"


@server.tool()
def browser_scroll(pixels: int = 800) -> str:
    """Page-ah keezha/mele scroll pannu (negative value = mele)."""
    page = _page()
    page.mouse.wheel(0, pixels)
    page.wait_for_timeout(600)
    return f"{pixels}px scroll pannitten: {page.url}"


@server.tool()
def browser_close() -> str:
    """Browser-ah close pannu (memory free aagum)."""
    try:
        if _state["context"] is not None:
            _state["context"].close()
        if _state["browser"] is not None:
            _state["browser"].close()
        if _state["pw"] is not None:
            _state["pw"].stop()
    finally:
        _state.update({"pw": None, "browser": None, "context": None, "page": None})
    return "Browser close pannitten. Memory free."


if __name__ == "__main__":
    server.run()
