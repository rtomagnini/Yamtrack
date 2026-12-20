from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from integrations.models import SpotifyConnection
from integrations.tasks import refresh_spotify_recent


@override_settings(SPOTIFY_CLIENT_ID="app", SPOTIFY_CLIENT_SECRET="secret",
                   SPOTIFY_REDIRECT_URI="http://testserver/spotify/callback/")
class SpotifyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="listener")
        self.client.force_login(self.user)

    def start(self):
        response = self.client.post(reverse("spotify_connect"))
        query = parse_qs(urlsplit(response.url).query)
        self.assertEqual(query["scope"], ["user-read-recently-played"])
        return query["state"][0]

    @patch("integrations.spotify.requests.request")
    def test_scheduled_refresh_and_manual_mode(self, request):
        track = {"type": "track", "id": "abc", "name": "Repeat"}
        items = [{"track": track, "played_at": f"2026-01-01T10:{minute}:00Z"} for minute in ("05", "05", "00")]
        request.side_effect = [
            Mock(status_code=200, json=Mock(return_value={"access_token": "a", "refresh_token": "b"})),
            Mock(status_code=200, json=Mock(return_value={"items": items})),
        ]
        self.client.get(reverse("spotify_callback"), {"state": self.start(), "code": "code"})
        refresh_spotify_recent()
        refresh_spotify_recent()
        connection = SpotifyConnection.objects.get()
        self.assertAlmostEqual((connection.next_sync - connection.last_synced).total_seconds(), 3600, delta=2)
        self.assertContains(self.client.get(reverse("spotify_recent")), "Repeat", count=2)
        self.client.post(reverse("spotify_interval"), {"interval": "0"})
        self.assertIsNone(SpotifyConnection.objects.get().next_sync)
        refresh_spotify_recent()
        self.assertEqual(request.call_count, 2)
        self.client.post(reverse("spotify_interval"), {"interval": "30"})
        self.assertEqual(SpotifyConnection.objects.get().interval, 30)

    @patch("integrations.spotify.requests.request")
    def test_invalid_state(self, request):
        self.start()
        self.client.get(reverse("spotify_callback"), {"state": "invalid", "code": "code"})
        request.assert_not_called()
        self.assertFalse(SpotifyConnection.objects.exists())

    @patch("integrations.spotify.requests.request")
    def test_connect_refresh_and_disconnect(self, request):
        def response(data):
            return Mock(status_code=200, json=Mock(return_value=data))

        request.side_effect = [
            response({"access_token": "first", "refresh_token": "private-refresh", "expires_in": 0}),
            response({"access_token": "renewed"}),
            response({"items": [{"played_at": "2026-01-01T10:00:00Z", "track": {
                "type": "track", "id": "abc", "name": "Example song", "artists": [{"name": "Singer"}],
            }}]}),
        ]
        self.assertContains(self.client.get(reverse("integrations")), "Connect Spotify")
        params = {"state": self.start(), "code": "code"}
        result = self.client.get(reverse("spotify_callback"), params, follow=True)
        self.assertContains(result, "Example song")
        self.assertNotIn("private-refresh", SpotifyConnection.objects.get().credentials)
        self.assertEqual(request.call_args.kwargs["headers"]["Authorization"], "Bearer renewed")
        self.client.get(reverse("spotify_callback"), params)
        self.assertEqual(request.call_count, 3)
        self.client.force_login(get_user_model().objects.create_user(username="other"))
        self.assertRedirects(self.client.get(reverse("spotify_recent")), reverse("integrations"))
        self.client.post(reverse("spotify_disconnect"))
        self.assertTrue(SpotifyConnection.objects.exists())
        self.client.force_login(self.user)
        self.client.post(reverse("spotify_disconnect"))
        self.assertFalse(SpotifyConnection.objects.exists())
