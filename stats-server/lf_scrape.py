"""Top artysci / utwory z publicznej strony profilu Last.fm (Playwright).

API Last.fm wymaga konta Pro, a widoki biblioteki z wyborem okresu wymagaja
logowania. Bez logowania jest tylko ranking "all time" bez liczby odtworzen.
Strona jest za JS challenge, stad prawdziwa przegladarka.
"""
import os
import urllib.parse

# opcjonalne proxy, gdy IP serwera jest limitowane przez Last.fm
PROXY = os.environ.get("LF_PROXY", "")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

def top(user, limit=5):
    artists, tracks = _fetch(urllib.parse.quote(user, safe=""))
    if not artists or not tracks:
        raise RuntimeError("Last.fm profile returned no card data")
    return artists[:limit], tracks[:limit]


def _fetch(user):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        # headless jest wykrywany przez challenge, dlatego przegladarka chodzi pod Xvfb
        kw = {
            "headless": False,
            "chromium_sandbox": True,
            "args": ["--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"],
        }
        if PROXY:
            kw["proxy"] = {"server": PROXY}
        browser = p.chromium.launch(**kw)
        try:
            page = browser.new_context(user_agent=UA, locale="en-US").new_page()
            page.route(
                "**/*",
                lambda r: r.abort()
                if r.request.resource_type in ("image", "font", "media")
                else r.continue_(),
            )
            page.goto(f"https://www.last.fm/user/{user}", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector("#top-tracks tr.chartlist-row", timeout=30000)
            artists = [
                a.inner_text().strip()
                for a in page.query_selector_all("#top-artists li.grid-items-item a.link-block-target")
            ]
            tracks = [
                (
                    row.query_selector("td.chartlist-name a").inner_text().strip(),
                    row.query_selector("td.chartlist-artist a").inner_text().strip(),
                )
                for row in page.query_selector_all("#top-tracks tr.chartlist-row")
            ]
        finally:
            browser.close()
    return artists, tracks
