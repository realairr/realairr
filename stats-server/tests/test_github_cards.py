import http.client
import io
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

os.environ.setdefault("GH_TOKEN", "test-token")

import server


class GitHubCardTests(unittest.TestCase):
    def setUp(self):
        cache = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(server, "CACHE_DIR", cache))
        self.enterContext(mock.patch.object(server, "_github_cards", {}))
        self.httpd = self.enterContext(server.ProfileServer(("127.0.0.1", 0), server.Handler))
        thread = threading.Thread(target=self.httpd.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.httpd.shutdown)

    def get(self, route):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=2)
        try:
            conn.request("GET", route)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def legacy_cards(self):
        expected = {}
        for route in server.GITHUB_ROUTES:
            body = f'<svg id="{route}"/>'
            name = route[1:].replace("/", "_") + ".svg"
            (Path(server.CACHE_DIR) / name).write_text(body, encoding="utf-8")
            expected[route] = body
        server._github_cards = server._load_github_cards()
        self.assertEqual(server._github_cards, expected)
        return expected

    def test_graphql_error_keeps_saved_cards_and_delays_retry(self):
        expected = self.legacy_cards()
        graph_error = io.BytesIO(b'{"errors":[{"message":"API rate limit exceeded"}]}')
        with (
            mock.patch.object(server.stats.urllib.request, "urlopen", return_value=graph_error) as request,
            mock.patch.object(server, "time") as clock,
        ):
            clock.sleep.side_effect = StopIteration
            with self.assertRaises(StopIteration):
                server._github_refresh_loop()
            request.assert_called_once()
            clock.sleep.assert_called_once_with(60)

        for route, body in expected.items():
            self.assertEqual(self.get(route), (200, body.encode()))

    def test_slow_refresh_keeps_serving_cards_then_publishes_all_three(self):
        expected = self.legacy_cards()
        fetching = threading.Event()
        release = threading.Event()

        def fetch():
            fetching.set()
            if not release.wait(5):
                raise TimeoutError("test did not release GitHub fetch")
            return {"repositories": {"nodes": []}}, {}, 0

        with mock.patch.object(server.stats, "fetch", side_effect=fetch) as github:
            with ThreadPoolExecutor(max_workers=1) as pool:
                refreshed = pool.submit(server._refresh_github_cards)
                try:
                    self.assertTrue(fetching.wait(2))
                    for route, body in expected.items():
                        self.assertEqual(self.get(route), (200, body.encode()))
                finally:
                    release.set()
                self.assertTrue(refreshed.result(timeout=2))
            github.assert_called_once()

        saved = server._load_github_cards()
        self.assertEqual(saved, server._github_cards)
        self.assertEqual(set(saved), set(expected))
        for route, body in saved.items():
            self.assertNotEqual(body, expected[route])
            self.assertEqual(self.get(route), (200, body.encode()))

    def test_empty_cache_returns_503_without_fetching(self):
        with mock.patch.object(server.stats, "fetch") as fetch:
            for route in server.GITHUB_ROUTES:
                self.assertEqual(self.get(route)[0], 503)
            fetch.assert_not_called()
