import unittest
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
        parseString(music.render())


if __name__ == "__main__":
    unittest.main()
