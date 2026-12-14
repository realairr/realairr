"""Serwer kart statystyk profilu na oraclearm (za Caddy: stats.realairr.cc/profile).

  /stats          - streak + jezyki ze wszystkich repo
  /langs/public   - jezyki tylko z publicznych repo
  /langs/private  - jezyki tylko z prywatnych repo
  /games          - top gry z Discorda (licznik rosnie od startu serwera)
  /music/card     - top artysci i utwory ze Spotify (30 dni)

Token GitHub bierzemy z PAT_1 (ten sam .env co github-readme-stats).
Karty GitHub odswiezamy w tle i podajemy ostatni gotowy wynik.
"""
import json
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("GH_TOKEN", os.environ.get("PAT_1", ""))
import stats  # noqa: E402 - stats czyta GH_TOKEN przy imporcie
import games  # noqa: E402
import music  # noqa: E402

TTL = max(1, int(os.environ.get("CACHE_TTL", 1800)))
RETRY_SECONDS = 60
PORT = int(os.environ.get("PORT", 8791))
BIND_ADDR = os.environ.get("BIND_ADDR", "127.0.0.1")
CACHE_DIR = os.environ.get("CACHE_DIR", "/data/last-good")
GITHUB_CACHE = "github-cards.json"
GITHUB_ROUTES = ("/stats", "/langs/public", "/langs/private")
_github_cards = {}


def _cached_svg(path):
    """Ostatni wyrenderowany SVG dla danej sciezki (albo None)."""
    f = os.path.join(CACHE_DIR, path.strip("/").replace("/", "_") + ".svg")
    try:
        with open(f, encoding="utf-8", newline="") as fh:
            return fh.read()
    except (OSError, UnicodeError):
        return None


def _store_cache(name, body):
    target = os.path.join(CACHE_DIR, name)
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
        return True
    except OSError:
        return False
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _load_github_cards():
    try:
        with open(os.path.join(CACHE_DIR, GITHUB_CACHE), encoding="utf-8") as fh:
            cards = json.load(fh)
        if isinstance(cards, dict) and all(
            isinstance(cards.get(path), str) and cards[path] for path in GITHUB_ROUTES
        ):
            return cards
    except (OSError, ValueError):
        pass
    # Older installs saved each card separately.
    return {path: _cached_svg(path) for path in GITHUB_ROUTES}


def _refresh_github_cards():
    global _github_cards
    user, days, commits = stats.fetch()
    cards = {
        "/stats": stats.render(user, days, commits),
        "/langs/public": stats.render_langs(user, "public"),
        "/langs/private": stats.render_langs(user, "private"),
    }
    # Swap the complete snapshot without locking request handlers.
    _github_cards = cards
    return _store_cache(GITHUB_CACHE, json.dumps(cards, ensure_ascii=False))


def _github_refresh_loop():
    while True:
        try:
            saved = _refresh_github_cards()
        except Exception as error:
            print(f"GitHub cards refresh failed: {type(error).__name__}", flush=True)
            time.sleep(RETRY_SECONDS)
        else:
            if not saved:
                print("GitHub cards refreshed, but cache could not be saved", flush=True)
            time.sleep(TTL)


def start_github_refresh():
    global _github_cards
    _github_cards = _load_github_cards()
    threading.Thread(target=_github_refresh_loop, name="github-cards", daemon=True).start()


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
        if path in GITHUB_ROUTES:
            body = _github_cards.get(path)
            if not body:
                self.send_error(503, "GitHub cards are not ready")
                return
        elif path in ("/games", "/music/card"):
            try:
                body = games.render() if path == "/games" else music.render()
            except Exception as error:
                self.log_error("render failed: %s", type(error).__name__)
                body = _cached_svg(path)
                if body is None:
                    self.send_error(502)
                    return
            else:
                if path == "/games":
                    _store_cache("games.svg", body)
        else:
            self.send_error(404)
            return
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
    with ProfileServer((BIND_ADDR, PORT), Handler) as httpd:
        games.start()
        music.start()
        start_github_refresh()
        print(f"profile-stats on :{PORT}", flush=True)
        httpd.serve_forever()
