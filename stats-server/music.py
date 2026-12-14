"""Karta muzyki: top artysci i utwory z ostatnich 30 dni, liczone ze Spotify.

Lanyard daje tylko biezacy utwor, wiec co 30 s zapisujemy odsluch (po 30 s
grania) do pliku JSON. Ranking rosnie od pierwszego zapisanego odsluchu.
"""
import base64
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from xml.sax.saxutils import escape

USER_ID = os.environ.get("DISCORD_ID", "894957673777356840")
FILE = os.environ.get("MUSIC_FILE", "/data/music.json")
POLL = 30
MIN_PLAYED = 30
WINDOW = 30 * 86400
IMAGE_HOSTS = {"i.scdn.co", "cdn-images.dzcdn.net", "cdns-images.dzcdn.net", "e-cdns-images.dzcdn.net"}
MAX_IMAGE_BYTES = 256 * 1024
FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,Menlo,monospace"
STYLE = """<style>
text{font-family:%s;fill:#1f2328}.m{fill:#59636e}.ph{fill:#eff2f5}
@media (prefers-color-scheme:dark){text{fill:#e6edf3}.m{fill:#9198a1}.ph{fill:#151b23}}
</style>""" % FONT

_lock = threading.Lock()
_plays = []  # {"at", "id", "len", "title", "artist", "art"}
_images = {}  # url okladki albo "artist:nazwa" -> data URI


def record(spotify, now):
    """Dopisuje odsluch; True gdy to nowy utwor grany co najmniej MIN_PLAYED s."""
    try:
        track = spotify["track_id"]
        start = spotify["timestamps"]["start"] / 1000
        length = spotify["timestamps"]["end"] / 1000 - start
        title, artist = spotify["song"], spotify["artist"].split(";")[0].strip()
    except (KeyError, TypeError, AttributeError):
        return False
    if not track or now - start < MIN_PLAYED:
        return False
    with _lock:
        last = _plays[-1] if _plays else None
        # pauza i wznowienie przesuwaja "start" - to nadal ten sam odsluch
        if last and last["id"] == track and now - last["at"] < last["len"]:
            return False
        _plays.append({"at": now, "id": track, "len": length, "title": title[:200],
                       "artist": artist[:200], "art": spotify.get("album_art_url")})
        while _plays[0]["at"] < now - WINDOW:
            del _plays[0]
    return True


def top(now, limit=5):
    with _lock:
        plays = [p for p in _plays if p["at"] >= now - WINDOW]
    artists = Counter(p["artist"] for p in plays).most_common(limit)
    meta = {p["id"]: p for p in plays}
    tracks = [(meta[i], n) for i, n in Counter(p["id"] for p in plays).most_common(limit)]
    return artists, tracks, min((p["at"] for p in plays), default=None)


def _get(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "realairr-profile"})
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("response too large")
    return payload


def _data_uri(url):
    parts = urllib.parse.urlsplit(url or "")
    if parts.scheme != "https" or parts.hostname not in IMAGE_HOSTS:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(_get(url, MAX_IMAGE_BYTES)).decode()


def _artist_photo(name):
    query = urllib.parse.urlencode({"q": name, "limit": 1})
    hits = json.loads(_get("https://api.deezer.com/search/artist?" + query, 128 * 1024)).get("data")
    url = hits[0].get("picture_medium") if hits else None
    return _data_uri(url and url.replace("/250x250-", "/56x56-"))


def _load_images():
    artists, tracks, _ = top(time.time())
    # ab67616d0000b273 = okladka 640 px, ab67616d00004851 = 64 px
    wanted = {f"artist:{name}": (_artist_photo, name) for name, _ in artists}
    for play, _ in tracks:
        if play["art"]:
            wanted[play["art"]] = (_data_uri, play["art"].replace("ab67616d0000b273", "ab67616d00004851"))
    for key, (load, arg) in wanted.items():
        if key not in _images:
            try:
                _images[key] = load(arg)
            except (OSError, ValueError, AttributeError) as error:
                print(f"music image failed: {type(error).__name__}", flush=True)
    for key in set(_images) - set(wanted):
        del _images[key]


def _save():
    with _lock:
        body = json.dumps(_plays)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.replace(tmp, FILE)


def _poll_once():
    data = json.loads(_get(f"https://api.lanyard.rest/v1/users/{USER_ID}", 256 * 1024))["data"]
    if record(data.get("spotify"), time.time()):
        _save()
    _load_images()


def _loop():
    while True:
        try:
            _poll_once()
        except Exception as error:  # Lanyard chwilowo pada - nastepna proba za chwile
            print(f"music poll failed: {type(error).__name__}", flush=True)
        time.sleep(POLL)


def start():
    try:
        with open(FILE, encoding="utf-8") as fh:
            _plays.extend(json.load(fh))
    except FileNotFoundError:
        pass
    threading.Thread(target=_loop, daemon=True).start()


def cut(text, length):
    return text if len(text) <= length else text[: length - 1] + "…"


def _plural(n):
    return f"{n} play" if n == 1 else f"{n} plays"


def render():
    now = time.time()
    artists, tracks, since = top(now)
    label = "last 30 days"
    if since and now - since < WINDOW - 86400:
        label = "since " + time.strftime("%d.%m", time.localtime(since))
    W, H = 860, 168
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">', STYLE,
           '<text class="m" x="4" y="12" font-size="10" letter-spacing="1">TOP ARTISTS</text>',
           '<text class="m" x="444" y="12" font-size="10" letter-spacing="1">TOP TRACKS</text>',
           f'<text class="m" x="{W - 4}" y="12" text-anchor="end" font-size="10">{label} · spotify</text>']
    if not tracks:
        out.append('<text class="m" x="4" y="46" font-size="11">No tracks recorded yet</text>')
    for i, (name, plays) in enumerate(artists):
        cx, cy, r = 46 + 84 * i, 52, 24
        img = _images.get(f"artist:{name}")
        out.append(f'<clipPath id="c{i}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>')
        out.append(f'<image href="{img}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
                   f'clip-path="url(#c{i})" preserveAspectRatio="xMidYMid slice"/>'
                   if img else f'<circle class="ph" cx="{cx}" cy="{cy}" r="{r}"/>')
        out.append(f'<text x="{cx}" y="{cy + r + 17}" text-anchor="middle" font-size="10.5" '
                   f'font-weight="700">{escape(cut(name, 12))}</text>')
        out.append(f'<text class="m" x="{cx}" y="{cy + r + 31}" text-anchor="middle" '
                   f'font-size="9.5">{_plural(plays)}</text>')
    for i, (play, plays) in enumerate(tracks):
        y = 22 + i * 28
        img = _images.get(play["art"])
        out.append(f'<clipPath id="t{i}"><rect x="444" y="{y}" width="22" height="22" rx="4"/></clipPath>')
        out.append(f'<image href="{img}" x="444" y="{y}" width="22" height="22" clip-path="url(#t{i})" '
                   f'preserveAspectRatio="xMidYMid slice"/>'
                   if img else f'<rect class="ph" x="444" y="{y}" width="22" height="22" rx="4"/>')
        out.append(f'<text x="476" y="{y + 15}" font-size="11"><tspan font-weight="700">'
                   f'{escape(cut(play["title"], 30))}</tspan><tspan class="m"> · '
                   f'{escape(cut(play["artist"], 20))}</tspan></text>')
        out.append(f'<text class="m" x="{W - 4}" y="{y + 15}" text-anchor="end" font-size="10">{_plural(plays)}</text>')
    out.append("</svg>")
    return "".join(out)
