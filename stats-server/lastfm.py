"""Zwarta karta Last.fm: top artysci i top utwory (all time).

Dane z publicznej strony profilu, zdjecia z Deezera. Obrazki wklejamy jako
data: URI - camo (proxy GitHuba) nie laduje obrazkow zagniezdzonych w SVG.
"""
import base64
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

import lf_scrape  # dane ze strony biblioteki (API Last.fm wymaga teraz Pro)

USER = os.environ.get("LASTFM_USER", "realairr_")
FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,Menlo,monospace"
TTL = 1800

STYLE = """<style>
text{font-family:%s;fill:#1f2328}.m{fill:#59636e}.ph{fill:#eff2f5}
@media (prefers-color-scheme:dark){text{fill:#e6edf3}.m{fill:#9198a1}.ph{fill:#151b23}}
</style>""" % FONT

_lock = threading.Lock()
_cache = {}  # klucz -> (czas, dane)
_img = {}  # url -> data URI (zdjecia sie nie zmieniaja, trzymamy bez limitu)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "realairr-profile"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def _data_uri(url):
    if not url:
        return None
    if url in _img:
        return _img[url]
    try:
        raw = _get(url)
        uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    except Exception:
        uri = None
    _img[url] = uri
    return uri


def _deezer(path, q):
    try:
        res = json.loads(_get(f"https://api.deezer.com/{path}?" + urllib.parse.urlencode({"q": q, "limit": 1})))
        return (res.get("data") or [None])[0]
    except Exception:
        return None


def cut(s, n):
    return s if len(s) <= n else s[: n - 1] + "…"


def _small(url):
    # do zwartej karty wystarcza miniatury 56px (mniejszy SVG)
    return url.replace("/250x250-", "/56x56-") if url else url


def _load():
    with _lock:
        hit = _cache.get("card")
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
    names, tracks = lf_scrape.top(USER)
    a = []
    for name in names:
        hit = _deezer("search/artist", name)
        a.append((name, _data_uri(_small(hit and hit.get("picture_medium")))))
    t = []
    for title, artist in tracks:
        # dopiski "(with ...)", "(feat. ...)", "- Remastered" tylko psuja trafienia
        clean = re.sub(r"\s*[\(\[].*?[\)\]]|\s+-\s+.*$", "", title).strip() or title
        hit = _deezer("search", f"{artist} {clean}")
        cover = hit and (hit.get("album") or {}).get("cover_medium")
        t.append((clean, artist, _data_uri(_small(cover))))
    with _lock:
        _cache["card"] = (time.time(), (a, t))
    return a, t


def render_compact():
    arts, trks = _load()
    W, H = 860, 168
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', STYLE]
    out.append('<text class="m" x="4" y="12" font-size="10" letter-spacing="1">TOP ARTISTS</text>')
    out.append('<text class="m" x="444" y="12" font-size="10" letter-spacing="1">TOP TRACKS</text>')
    out.append(
        f'<text class="m" x="{W - 4}" y="12" text-anchor="end" font-size="10">all time · last.fm</text>'
    )
    col = 84
    for i, (name, img) in enumerate(arts):
        cx, cy, r = 4 + col * i + col / 2, 52, 24
        out.append(f'<clipPath id="c{i}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>')
        out.append(
            f'<image href="{img}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
            f'clip-path="url(#c{i})" preserveAspectRatio="xMidYMid slice"/>'
            if img else f'<circle class="ph" cx="{cx}" cy="{cy}" r="{r}"/>'
        )
        out.append(
            f'<text x="{cx}" y="{cy + r + 17}" text-anchor="middle" font-size="10.5" font-weight="700">'
            f"{escape(cut(name, 12))}</text>"
        )
    for i, (title, artist, img) in enumerate(trks):
        y = 22 + i * 28
        out.append(f'<clipPath id="t{i}"><rect x="444" y="{y}" width="22" height="22" rx="4"/></clipPath>')
        out.append(
            f'<image href="{img}" x="444" y="{y}" width="22" height="22" clip-path="url(#t{i})" '
            f'preserveAspectRatio="xMidYMid slice"/>'
            if img else f'<rect class="ph" x="444" y="{y}" width="22" height="22" rx="4"/>'
        )
        out.append(
            f'<text x="476" y="{y + 15}" font-size="11"><tspan font-weight="700">{escape(cut(title, 34))}</tspan>'
            f'<tspan class="m"> · {escape(cut(artist, 24))}</tspan></text>'
        )
    out.append("</svg>")
    return "".join(out)
