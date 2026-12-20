from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from app import statistics
from app.models import Game, GameSession, Item, MediaTypes, Sources, Status
from app.wrapped import generate_wrapped
from integrations.imports.spotify import import_rows, save_recent
from integrations.models import SpotifyConnection
from integrations.spotify import _recent_key, fill_durations

pytestmark = pytest.mark.django_db


def test_import_resolves_duration_once_per_track(django_user_model):
    user = django_user_model.objects.create_user(username="history")
    connection = SpotifyConnection.objects.create(user=user, credentials="unused")
    row = {"ts": "2025-01-01T10:00:00Z", "spotify_track_uri": "spotify:track:" + "a" * 22,
           "master_metadata_track_name": "Song", "ms_played": 5000}
    import_rows([row, dict(row, ts="2025-01-01T11:00:00Z")], user.pk)
    with patch("integrations.spotify._access_token", return_value="token"), patch(
        "integrations.spotify._request", return_value={"duration_ms": 210000},
    ) as request:
        fill_durations(connection)
        fill_durations(connection)
        request.assert_called_once()
    assert statistics.get_user_media(user, None, None)[2:] == (2, 7)


@pytest.mark.parametrize("api_first", [True, False])
def test_full_tracks_overlap_game_and_merge_with_history(django_user_model, api_first):
    user = django_user_model.objects.create_user(username="playing")
    now = timezone.now().replace(microsecond=0)
    item = Item.objects.create(title="Game", media_id="1", media_type=MediaTypes.GAME, source=Sources.MANUAL)
    game, = Game.objects.bulk_create([Game(user=user, item=item, status=Status.IN_PROGRESS)])
    GameSession.objects.bulk_create([GameSession(game=game, minutes=30, session_date=now)])
    song = {"id": "abc", "name": "Song", "artists": "Band", "album": "Album",
            "played": now.replace(microsecond=123000), "duration_ms": 180000}
    row = {"ts": now.isoformat(), "spotify_track_uri": "spotify:track:abc",
           "master_metadata_track_name": "Song", "ms_played": 5000, "skipped": True}
    if api_first:
        save_recent([song], user.pk)
        assert statistics.get_user_media(user, None, None)[2:] == (2, 33)
    import_rows([row], user.pk)
    save_recent([song], user.pk)
    import_rows([row], user.pk)
    assert statistics.get_user_media(user, None, None)[2:] == (2, 33)
    trend = statistics.get_watch_time_timeseries(user, None, None)
    assert sum(trend["datasets"][0]["data"]) == 33
    assert sum(trend["activities"]) == 2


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
        assert data["plays"] == 2
        assert data["tracks"] == 1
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
        assert recap.data["music"]["plays"] == 2
        client.force_login(other)
        assert client.get(url).status_code == 404
