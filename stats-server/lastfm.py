"""Render the published Last.fm data as SVG without network access."""
import json
import os
import re
import stat
from pathlib import Path
from xml.sax.saxutils import escape

CARD = Path("/card-cache/lastfm.json")
MAX_CARD_BYTES = 1024 * 1024
JPEG = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/]+={0,2}")

FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,Menlo,monospace"

STYLE = """<style>
text{font-family:%s;fill:#1f2328}.m{fill:#59636e}.ph{fill:#eff2f5}
@media (prefers-color-scheme:dark){text{fill:#e6edf3}.m{fill:#9198a1}.ph{fill:#151b23}}
</style>""" % FONT


def cut(text, length):
    return text if len(text) <= length else text[:length - 1] + "\u2026"


def read_card():
    def open_cache(path, flags):
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    with open(CARD, "rb", opener=open_cache) as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("Invalid Last.fm cache file")
        raw = source.read(MAX_CARD_BYTES + 1)
    if len(raw) > MAX_CARD_BYTES:
        raise ValueError("Last.fm card exceeds size limit")
    card = json.loads(raw)
    if not isinstance(card, dict):
        raise ValueError("Invalid Last.fm card")

    def read_rows(key, length):
        rows = card.get(key)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 5:
            raise ValueError("Invalid Last.fm rows")
        safe = []
        for row in rows:
            if not isinstance(row, list) or len(row) != length:
                raise ValueError("Invalid Last.fm row")
            text, image = row[:-1], row[-1]
            if any(not isinstance(value, str) or len(value) > 200 for value in text):
                raise ValueError("Invalid Last.fm text")
            if not isinstance(image, str) or len(image) > 90_000 or not JPEG.fullmatch(image):
                image = None
            safe.append((*text, image))
        return safe

    return read_rows("artists", 2), read_rows("tracks", 3)


def render_compact():
    arts, trks = read_card()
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
