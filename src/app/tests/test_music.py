from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from app.wrapped import generate_wrapped
from integrations.imports.spotify import import_rows
from integrations.models import SpotifyConnection
from integrations.spotify import _recent_key

pytestmark = pytest.mark.django_db


def test_home_uses_cached_music_only(client, django_user_model):
    user = django_user_model.objects.create_user(username="music-home")
    connection = SpotifyConnection.objects.create(user=user, credentials="unused", last_synced=timezone.now())
    client.force_login(user)
    key = _recent_key(connection)
    cache.set(key, [{"id": "test", "cover": "https://example.com/song.jpg", "name": "My song", "artists": "Band"}])
    try:
        with patch("integrations.spotify._request") as api:
            page = client.get(reverse("home"))
            assert b"https://example.com/song.jpg" in page.content
            assert b"https://open.spotify.com/track/test" in page.content
            api.assert_not_called()
    finally:
        cache.delete(key)


def test_music_pages_and_published_recap(client, django_user_model):
    user = django_user_model.objects.create_user(username="listener")
    other = django_user_model.objects.create_user(username="second")
    client.force_login(user)
    row = {
        "master_metadata_track_name": "Song A", "master_metadata_album_artist_name": "Singer",
        "master_metadata_album_album_name": "Album", "spotify_track_uri": "spotify:track:abc",
        "ts": "2025-12-26T23:10:00Z", "ms_played": 30001,
    }
    import_rows([row, dict(row, ts="2025-12-27T00:10:00Z", ms_played=29999),
                 dict(row, ts="2025-12-27T23:00:00Z", ms_played=40000)], user.pk)
    import_rows([dict(row, master_metadata_track_name="Private song")], other.pk)
    with timezone.override(ZoneInfo("Europe/Madrid")):
        day = "2025-12-27"
        result = client.get(reverse("statistics"), {"start-date": day, "end-date": day})
        data = result.context["music"]
        assert data["time"] == "1 min 00 s"
        assert data["plays"] == data["tracks"] == 1
        assert data["rankings"]["plays"]["Artists"][0]["name"] == "Singer"
        assert b"Song A" in result.content
        days = client.get(reverse("music_timeline"), {"start": day, "end": day})
        assert b"1 min 00 s" in days.content
        detail = client.get(reverse("music_timeline"), {"day": day})
        assert detail.content.count(b"Song A") == 2
        assert b"Private song" not in detail.content
        recap = generate_wrapped(user, 2025)
        assert recap.data["music"]["month"] == "December"
        assert recap.data["music"]["time"] == "1 min 00 s"
        assert b"Your soundtrack" in client.get(reverse("wrapped_year", args=[2025])).content
        recap.data = {"original": 1}
        recap.save()
        url = reverse("wrapped_music", args=[2025])
        preview = client.get(url)
        recap.refresh_from_db()
        assert recap.data == {"original": 1}
        client.post(url, {"preview": preview.context["preview"]})
        recap.refresh_from_db()
        assert recap.data["original"] == 1
        assert recap.data["music"]["plays"] == 1
        client.force_login(other)
        assert client.get(url).status_code == 404
