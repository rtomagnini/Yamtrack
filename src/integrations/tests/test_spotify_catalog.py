"""Offline checks for the Spotify metadata worker."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from django.core.cache import cache

from app import music
from integrations import spotify, spotify_catalog
from integrations.imports.spotify import import_rows
from integrations.models import SpotifyConnection, SpotifyListen

pytestmark = pytest.mark.django_db

BASIC = dict(
    endTime="2026-01-01 10:00", trackName="Song", artistName="Band", msPlayed=10000
)
TRACK = {
    "name": "Song",
    "artists": [{"name": "Band", "id": "b" * 22}],
    "album": {"name": "Album", "images": [{"url": "https://example.org/album.jpg"}]},
    "id": "a" * 22,
    "duration_ms": 180000,
}


@pytest.fixture
def connection(django_user_model):
    cache.clear()
    user = django_user_model.objects.create_user(username="fan")
    yield SpotifyConnection.objects.create(user=user, credentials="unused")
    cache.clear()


def test_catalog_search_and_wrapped(connection):
    rows = [BASIC, dict(BASIC, endTime="2026-01-03 10:00"), dict(BASIC, msPlayed=0)]
    import_rows(rows, connection.user_id)
    with (
        patch.object(spotify, "_access_token", return_value="token"),
        patch.object(
            spotify,
            "_request",
            return_value={"tracks": {"items": [TRACK]}},
        ) as api,
    ):
        spotify_catalog.enrich_history(connection)
        spotify_catalog.enrich_history(connection)
        api.assert_called_once()
        api.side_effect = [
            TRACK,
            {"images": [{"url": "https://example.org/artist.jpg"}]},
        ]
        with patch(
            "django.utils.timezone.localdate",
            return_value=datetime(2026, 12, 27).date(),
        ):
            spotify_catalog.queue_annual_artwork(connection)
        spotify.fill_ranking_covers(connection)
    assert SpotifyListen.objects.get(ms_played=0).duration_ms is None
    assert "0 added" in import_rows(rows, connection.user_id)
    with patch.object(spotify, "_request", side_effect=AssertionError):
        data = music.summary(
            connection.user,
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 12, 28, tzinfo=UTC),
            annual=True,
        )
    assert data["plays"] == 2 and data["ms"] == 360000
    ranking = data["rankings"]["ms"]
    assert ranking["Artists"][0]["cover"].endswith("artist.jpg")
    assert ranking["Tracks"][0]["cover"].endswith("album.jpg")
    assert ranking["Albums"][0]["name"] == "Album"
    assert data["months"][0]["ms"][0]["cover"].endswith("album.jpg")


def test_local_match_overrides_search(connection):
    detailed = {
        "ts": "2026-01-04T10:00:00Z",
        "master_metadata_track_name": "Song",
        "master_metadata_album_artist_name": "Band",
        "spotify_track_uri": "spotify:track:abc",
        "master_metadata_album_album_name": "Record",
        "ms_played": 50000,
    }
    import_rows([detailed, BASIC], connection.user_id)
    SpotifyListen.objects.filter(uri=detailed["spotify_track_uri"]).update(
        duration_ms=123000
    )
    with patch.object(spotify, "_access_token", side_effect=AssertionError):
        spotify_catalog.enrich_history(connection)
    assert SpotifyListen.objects.filter(album="Record", duration_ms=123000).count() == 2


@pytest.mark.parametrize(
    "items", [[], [TRACK, dict(TRACK, id="c" * 22)], [dict(TRACK, name="Wrong")]]
)
def test_unresolved_search_is_cached(connection, items):
    import_rows([BASIC], connection.user_id)
    with (
        patch.object(spotify, "_access_token", return_value="token"),
        patch.object(
            spotify,
            "_request",
            return_value={"tracks": {"items": items}},
        ) as api,
    ):
        spotify_catalog.enrich_history(connection)
        spotify_catalog.enrich_history(connection)
        api.assert_called_once()
    assert SpotifyListen.objects.get().uri == ""


def test_background_limit_and_backoff(connection):
    import_rows([dict(BASIC, trackName=str(i)) for i in range(10)], connection.user_id)
    with (
        patch.object(spotify, "_access_token", return_value="token"),
        patch.object(
            spotify,
            "_request",
            return_value={"tracks": {"items": []}},
        ) as api,
    ):
        spotify_catalog.enrich_history(connection)
        cache.set("spotify:pause", True, 60)
        spotify_catalog.enrich_history(connection)
        assert api.call_count == spotify_catalog.BATCH
