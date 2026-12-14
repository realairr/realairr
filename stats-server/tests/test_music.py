import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.dom.minidom import parseString

import music

NOW = 2_000_000_000.0


def spotify(track, started_ago, now=NOW):
    start = (now - started_ago) * 1000
    return {"track_id": track, "song": f"<{track}>", "artist": "A; B", "album_art_url": None,
            "timestamps": {"start": start, "end": start + 200_000}}


class MusicTests(unittest.TestCase):
    def setUp(self):
        music._plays.clear()

    def test_counts_each_listen_once(self):
        self.assertFalse(music.record(spotify("x", 10), NOW))  # za krotko
        self.assertFalse(music.record(None, NOW))
        self.assertTrue(music.record(spotify("x", 40), NOW))
        self.assertFalse(music.record(spotify("x", 70), NOW + 30))  # ten sam
        self.assertFalse(music.record(spotify("x", 40, NOW + 120), NOW + 120))  # po pauzie
        self.assertTrue(music.record(spotify("x", 40, NOW + 300), NOW + 300))  # powtorka
        artists, tracks, _ = music.top(NOW + 300)
        self.assertEqual(artists, [("A", 2)])
        self.assertEqual(tracks[0][1], 2)

    def test_window_and_render(self):
        music.record(spotify("old", 40), NOW)
        self.assertEqual(music.top(NOW + music.WINDOW + 1)[1], [])
        self.assertTrue(music._prune(NOW + music.WINDOW + 1))
        self.assertEqual(music._plays, [])
        parseString(music.render())

    def test_expired_or_invalid_presence_is_not_recorded(self):
        self.assertFalse(music.record(spotify("ended", 201), NOW))
        invalid = spotify("valid-id", 40)
        invalid["track_id"] = []
        self.assertFalse(music.record(invalid, NOW))
        self.assertEqual(music._plays, [])

    def test_invalid_xml_characters_are_removed(self):
        presence = spotify("valid-id", 40)
        presence["song"] = "One\x00 valid title"
        self.assertTrue(music.record(presence, NOW))
        parseString(music.render())

    def test_images_enforce_https_hosts_and_raster_format(self):
        allowed = "https://i.scdn.co/image/sample"
        with mock.patch.object(music, "_get", return_value=b"\xff\xd8\xfftest") as fetch:
            for url in (None, "http://i.scdn.co/image/sample",
                        "https://example.invalid/image", "https://i.scdn.co:444/image",
                        "https://user@i.scdn.co/image"):
                self.assertIsNone(music._data_uri(url))
            fetch.assert_not_called()
            self.assertTrue(music._data_uri(allowed).startswith("data:image/jpeg;base64,"))
            fetch.return_value = b"not an image"
            self.assertIsNone(music._data_uri(allowed))
        self.assertIsNone(music.NoRedirect().redirect_request(None, None, 302, "", {}, ""))

    def test_invalid_history_does_not_break_startup_or_overwrite_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.json"
            original = b'{"incomplete":'
            path.write_bytes(original)
            with mock.patch.object(music, "FILE", path), mock.patch.object(music.threading, "Thread") as thread:
                music.start()
                thread.assert_called_once_with(
                    target=music._loop, args=(False,), name="music-history", daemon=True
                )
                thread.return_value.start.assert_called_once()
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(music._plays, [])

    def test_existing_history_keeps_valid_entries(self):
        self.assertTrue(music.record(spotify("valid-id", 40), NOW))
        valid = music._plays[0]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.json"
            path.write_text(json.dumps([valid, {"unexpected": True}]), encoding="utf-8")
            with mock.patch.object(music, "FILE", path):
                self.assertEqual(music._read_history(NOW), ([valid], False))


if __name__ == "__main__":
    unittest.main()
