"""Refresh Last.fm outside the public request path and publish data atomically."""
import base64
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import lf_scrape

CARD = Path("/card-cache/lastfm.json")
USER = os.environ.get("LASTFM_USER", "realairr_")
IMAGE_HOSTS = {
    "cdn-images.dzcdn.net",
    "cdns-images.dzcdn.net",
    "e-cdns-images.dzcdn.net",
}
MAX_IMAGE_BYTES = 64 * 1024
REFRESH_SECONDS = 1800
RETRY_SECONDS = 600


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(NoRedirect())


def get(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "realairr-profile"})
    with _opener.open(request, timeout=10) as response:
        payload = response.read(limit + 1)
        if len(payload) > limit:
            raise ValueError("Upstream response exceeds size limit")
        return payload


def art(url):
    if not isinstance(url, str):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme != "https" or parts.hostname not in IMAGE_HOSTS
                or parts.port not in (None, 443) or parts.username is not None
                or parts.password is not None):
            return None
        payload = get(url.replace("/250x250-", "/56x56-"), MAX_IMAGE_BYTES)
        if not payload.startswith(b"\xff\xd8\xff"):
            return None
        return "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")
    except (OSError, ValueError):
        return None


def search(kind, query):
    url = f"https://api.deezer.com/{kind}?" + urllib.parse.urlencode({"q": query, "limit": 1})
    try:
        result = json.loads(get(url, 128 * 1024))
    except (OSError, ValueError):
        return {}
    hits = result.get("data") if isinstance(result, dict) else None
    if isinstance(hits, list) and hits and isinstance(hits[0], dict):
        return hits[0]
    return {}


def refresh():
    names, tracks = lf_scrape.top(USER)
    artists = []
    for name in names:
        hit = search("search/artist", name)
        artists.append((name[:200], art(hit.get("picture_medium"))))
    songs = []
    for title, artist in tracks:
        clean = re.sub(r"\s*[\(\[].*?[\)\]]|\s+-\s+.*$", "", title).strip() or title
        hit = search("search", f"{artist} {clean}")
        album = hit.get("album")
        cover = album.get("cover_medium") if isinstance(album, dict) else None
        songs.append((clean[:200], artist[:200], art(cover)))
    candidate = CARD.with_suffix(".tmp")
    candidate.write_text(json.dumps({"artists": artists, "tracks": songs}), encoding="utf-8")
    candidate.replace(CARD)


if __name__ == "__main__":
    while True:
        try:
            refresh()
        except Exception as error:
            print(f"Last.fm refresh failed: {type(error).__name__}", flush=True)
            time.sleep(RETRY_SECONDS)
        else:
            print("Last.fm card refreshed", flush=True)
            time.sleep(REFRESH_SECONDS)
