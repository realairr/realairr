"""Serwer kart statystyk profilu na oraclearm (za Caddy: stats.realairr.cc/profile).

  /stats          - streak + jezyki ze wszystkich repo
  /langs/public   - jezyki tylko z publicznych repo
  /langs/private  - jezyki tylko z prywatnych repo
  /games          - top gry z Discorda (licznik rosnie od startu serwera)
  /lastfm/card      - top artysci i utwory z Last.fm (all time)

Token GitHub bierzemy z PAT_1 (ten sam .env co github-readme-stats), dane
cache'ujemy na 30 min, zeby nie mielic API przy kazdym wejsciu na profil.
"""
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("GH_TOKEN", os.environ.get("PAT_1", ""))
import stats  # noqa: E402 - stats czyta GH_TOKEN przy imporcie
import lastfm  # noqa: E402
import games  # noqa: E402

TTL = int(os.environ.get("CACHE_TTL", 1800))
PORT = int(os.environ.get("PORT", 8791))
BIND_ADDR = os.environ.get("BIND_ADDR", "127.0.0.1")

_lock = threading.Lock()
_cache = {"at": 0.0, "data": None}


def data():
    with _lock:
        if _cache["data"] is None or time.time() - _cache["at"] > TTL:
            _cache["data"] = stats.fetch()
            _cache["at"] = time.time()
        return _cache["data"]


CACHE_DIR = os.environ.get("CACHE_DIR", "/data/last-good")


def _cached_svg(path):
    """Ostatni wyrenderowany SVG dla danej sciezki (albo None)."""
    f = os.path.join(CACHE_DIR, path.strip("/").replace("/", "_") + ".svg")
    try:
        with open(f, "rb") as fh:
            return fh.read().decode("utf-8")
    except OSError:
        return None


def _store_svg(path, body):
    target = os.path.join(CACHE_DIR, path.strip("/").replace("/", "_") + ".svg")
    temporary = None
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=CACHE_DIR, mode="w", encoding="utf-8", delete=False
        ) as fh:
            temporary = fh.name
            fh.write(body)
        os.replace(temporary, target)
        temporary = None
    except OSError:
        pass
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


class ProfileServer(ThreadingHTTPServer):
    def __init__(self, address, handler, max_requests=16):
        self.slots = threading.BoundedSemaphore(max_requests)
        super().__init__(address, handler)

    def get_request(self):
        request, address = super().get_request()
        request.settimeout(10)
        return request, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Connection: close\r\nContent-Length: 0\r\n\r\n"
                )
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        try:
            if path == "/stats":
                body = stats.render(*data())
            elif path in ("/langs/public", "/langs/private"):
                body = stats.render_langs(data()[0], path.rsplit("/", 1)[1])
            elif path == "/games":
                body = games.render()
            elif path == "/lastfm/card":
                body = lastfm.render_compact()
            else:
                self.send_error(404)
                return
        except Exception as e:  # GitHub API padlo itp.
            # zamiast 502 (GitHub pokazuje zlamany obrazek) oddaj ostatni dobry SVG
            self.log_error("render failed: %s", type(e).__name__)
            body = _cached_svg(path)
            if body is None:
                self.send_error(502)
                return
        else:
            if path != "/lastfm/card":
                _store_svg(path, body)
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "image/svg+xml; charset=utf-8")
        # camo (proxy GitHuba) respektuje no-cache; swiezosc trzyma nasz cache po stronie serwera
        self.send_header("cache-control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("content-length", str(len(raw)))
        self.send_header("x-content-type-options", "nosniff")
        self.send_header(
            "content-security-policy",
            "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox",
        )
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    games.start()
    print(f"profile-stats on :{PORT}", flush=True)
    ProfileServer((BIND_ADDR, PORT), Handler).serve_forever()
