import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from integrations.models import SpotifyListen


class SpotifyHistoryTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="listener")
        self.client.force_login(self.user)
        self.row = {
            "ts": "2025-12-31T23:59:00Z", "ms_played": 30000, "skipped": False,
            "master_metadata_track_name": "Track", "spotify_track_uri": "spotify:track:abc",
            "master_metadata_album_artist_name": "Singer", "master_metadata_album_album_name": "Album",
            "ip_addr": "private", "platform": "private",
        }

    def upload(self, rows):
        file = SimpleUploadedFile("audio.json", json.dumps(rows).encode())
        return self.client.post(reverse("spotify_import"), {"history": file})

    def test_import_overlap_and_totals(self):
        repeated = dict(self.row, ts="2026-01-01T00:01:00Z", skipped=True, ms_played=29999)
        local = dict(self.row, spotify_track_uri=None, ms_played=1)
        result = self.upload([
            self.row, self.row, repeated, local, {"episode_name": "Podcast"},
            {"audiobook_uri": "book"}, {}, dict(self.row, ms_played=-1),
        ])
        self.assertEqual(result.status_code, 202)
        url = result.json()["url"]
        self.assertIn("3 added · 1 duplicates · 2 non-music · 2 errors", self.client.get(url).json()["summary"])
        overlap = self.upload([dict(self.row, ts="2026-01-01T00:59:00+01:00"), repeated, local])
        self.assertIn("0 added · 3 duplicates", self.client.get(overlap.json()["url"]).json()["summary"])
        self.assertEqual(SpotifyListen.objects.count(), 3)
        self.assertTrue(SpotifyListen.objects.get(ms_played=29999).skipped)
        page = self.client.get(reverse("import_data"))
        self.assertContains(page, "0 h 1 min")
        self.assertEqual(page.context["music"]["plays"], 3)
        self.client.force_login(get_user_model().objects.create_user(username="other"))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.upload([self.row])
        self.assertEqual(SpotifyListen.objects.count(), 4)

    def test_standard_history_keeps_replays_and_upgrades_to_extended(self):
        basic = {"endTime": "2025-12-31 23:59", "trackName": "Track",
                 "artistName": "Singer", "msPlayed": 30000}
        rows = [basic, dict(basic, msPlayed=7000)]
        for batch in (rows, rows, [dict(self.row, ts="2025-12-31T23:59:37Z")], rows):
            self.assertEqual(self.upload(batch).status_code, 202)
            self.assertEqual(SpotifyListen.objects.count(), 2)
        self.assertEqual(SpotifyListen.objects.get(ms_played=30000).album, "Album")

    def test_standard_history_and_repeated_api_sync(self):
        from datetime import UTC, datetime

        from integrations.imports.spotify import save_recent

        recent = [{"id": "abc", "name": "Track", "artists": "Singer, Guest",
                   "album": "Album", "duration_ms": 180000,
                   "played": datetime(2025, 12, 31, 23, 59, 48, tzinfo=UTC)}]
        basic = {"endTime": "2025-12-31 23:59", "trackName": "Track",
                 "artistName": "Singer", "msPlayed": 30000}
        rows = [basic, dict(basic, msPlayed=7000)]
        self.upload(rows)
        for _ in range(2):
            save_recent(recent, self.user.pk)
            self.assertEqual(SpotifyListen.objects.count(), 2)
            self.upload(rows)
            self.assertEqual(SpotifyListen.objects.count(), 2)
        self.assertEqual(SpotifyListen.objects.get(from_api=True).duration_ms, 180000)

    @patch("integrations.spotify.import_spotify.delay")
    def test_private_fields_removed_before_queue(self, delay):
        self.assertEqual(self.upload([{"endTime": "2020"}]).status_code, 400)
        result = self.upload([self.row])
        job = delay.call_args.kwargs["job"]
        key = f"spotify-import:{self.user.pk}:{job}"
        self.addCleanup(cache.delete, key)
        self.assertNotIn("private", str(cache.get(key)))
        self.assertEqual(self.client.get(result.json()["url"]).json(), {"pending": True})
