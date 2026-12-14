"""Karta muzyki: top artysci i utwory z ostatnich 30 dni, liczone ze Spotify.

Lanyard daje tylko biezacy utwor, wiec co 30 s zapisujemy odsluch (po 30 s
grania) do pliku JSON. Ranking rosnie od pierwszego zapisanego odsluchu.
"""
import base64
import json
import math
import os
import re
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
MAX_HISTORY_BYTES = 32 * 1024 * 1024
INVALID_XML = re.compile(r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]")
FONT = "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,Menlo,monospace"
STYLE = """<style>
text{font-family:%s;fill:#1f2328}.m{fill:#59636e}.ph{fill:#eff2f5}
@media (prefers-color-scheme:dark){text{fill:#e6edf3}.m{fill:#9198a1}.ph{fill:#151b23}}
</style>""" % FONT

_lock = threading.Lock()
_plays = []  # {"at", "id", "len", "title", "artist", "art"}
_images = {}  # url okladki albo "artist:nazwa" -> data URI


def _image_url(url):
    if not isinstance(url, str) or len(url) > 512:
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme == "https" and parts.hostname in IMAGE_HOSTS
                and parts.port in (None, 443) and parts.username is None
                and parts.password is None):
            return url
    except ValueError:
        pass
    return None


def _play(track, start, length, title, artist, art):
    if (not isinstance(track, str) or not 1 <= len(track) <= 64
            or not isinstance(title, str) or not isinstance(artist, str)
            or not isinstance(start, (int, float)) or not isinstance(length, (int, float))
            or not math.isfinite(start) or not math.isfinite(length) or length < MIN_PLAYED):
        return None
    return {"at": start, "id": track, "len": length,
            "title": INVALID_XML.sub("", title[:200]),
            "artist": INVALID_XML.sub("", artist[:200]), "art": _image_url(art)}


def record(spotify, now):
    """Dopisuje odsluch; True gdy to nowy utwor grany co najmniej MIN_PLAYED s."""
    try:
        track = spotify["track_id"]
        start = spotify["timestamps"]["start"] / 1000
        end = spotify["timestamps"]["end"] / 1000
        title, artist = spotify["song"], spotify["artist"].split(";")[0].strip()
    except (KeyError, TypeError, AttributeError, OverflowError):
        return False
    if not (start + MIN_PLAYED <= now <= end):
        return False
    play = _play(track, now, end - start, title, artist, spotify.get("album_art_url"))
    if play is None:
        return False
    with _lock:
        last = _plays[-1] if _plays else None
        # pauza i wznowienie przesuwaja "start" - to nadal ten sam odsluch
        if last and last["id"] == track and now - last["at"] < last["len"]:
            return False
        _plays.append(play)
    return True


def top(now, limit=5):
    with _lock:
        plays = [p for p in _plays if p["at"] >= now - WINDOW]
    artists = Counter(p["artist"] for p in plays).most_common(limit)
    meta = {p["id"]: p for p in plays}
    tracks = [(meta[i], n) for i, n in Counter(p["id"] for p in plays).most_common(limit)]
    return artists, tracks, min((p["at"] for p in plays), default=None)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(NoRedirect())


def _get(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "realairr-profile"})
    with _opener.open(request, timeout=10) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("response too large")
    return payload


def _data_uri(url):
    if not _image_url(url):
        return None
    payload = _get(url, MAX_IMAGE_BYTES)
    if payload.startswith(b"\xff\xd8\xff"):
        kind = "jpeg"
    elif payload.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    else:
        return None
    return f"data:image/{kind};base64," + base64.b64encode(payload).decode("ascii")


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
        body = json.dumps(_plays, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_HISTORY_BYTES:
        raise ValueError("history exceeds file size limit")
    tmp = FILE + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(body)
    os.replace(tmp, FILE)


def _poll_once():
    data = json.loads(_get(f"https://api.lanyard.rest/v1/users/{USER_ID}", 256 * 1024))["data"]
    return data.get("listening_to_spotify") is True and record(data.get("spotify"), time.time())


def _prune(now):
    with _lock:
        kept = [play for play in _plays if play["at"] >= now - WINDOW]
        if len(kept) == len(_plays):
            return False
        _plays[:] = kept
        return True


def _loop(can_save):
    dirty = False
    while True:
        dirty = _prune(time.time()) or dirty
        try:
            dirty = _poll_once() or dirty
        except Exception as error:  # Lanyard chwilowo pada - nastepna proba za chwile
            print(f"music poll failed: {type(error).__name__}", flush=True)
        if dirty and can_save:
            try:
                _save()
            except (OSError, ValueError) as error:
                print(f"music history save failed: {type(error).__name__}", flush=True)
            else:
                dirty = False
        try:
            _load_images()
        except Exception as error:
            print(f"music artwork refresh failed: {type(error).__name__}", flush=True)
        time.sleep(POLL)


def _read_history(now):
    with open(FILE, "rb") as fh:
        payload = fh.read(MAX_HISTORY_BYTES + 1)
    if len(payload) > MAX_HISTORY_BYTES:
        raise ValueError("history file too large")
    history = json.loads(payload)
    if not isinstance(history, list):
        raise ValueError("invalid music history")
    plays = []
    complete = True
    for row in history:
        try:
            play = _play(row["id"], row["at"], row["len"], row["title"], row["artist"], row["art"])
        except (KeyError, TypeError, OverflowError):
            play = None
        if play is None or play["at"] > now + POLL:
            complete = False
        else:
            plays.append(play)
    return sorted(plays, key=lambda play: play["at"]), complete


def start():
    can_save = True
    try:
        plays, can_save = _read_history(time.time())
        _plays.extend(plays)
        if not can_save:
            print("music history contains invalid entries; original kept", flush=True)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError) as error:
        can_save = False
        # Leave the original data for repair and keep the other cards running.
        print(f"music history could not be loaded: {type(error).__name__}", flush=True)
    threading.Thread(target=_loop, args=(can_save,), name="music-history", daemon=True).start()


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
