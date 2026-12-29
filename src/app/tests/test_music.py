from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from app import music, statistics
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


def test_wrapped_matches_statistics_at_local_new_year(django_user_model):
    user = django_user_model.objects.create_user(username="year-end")
    zone = ZoneInfo("Europe/Madrid")
    start = datetime(2025, 1, 1, tzinfo=zone)
    stop = datetime(2026, 1, 1, tzinfo=zone)
    item = Item.objects.create(title="Game", media_id="1", media_type=MediaTypes.GAME, source=Sources.MANUAL)
    game, = Game.objects.bulk_create([Game(user=user, item=item, status=Status.IN_PROGRESS)])
    GameSession.objects.bulk_create([
        GameSession(game=game, minutes=30, session_date=stop - timedelta(minutes=5)),
        GameSession(game=game, minutes=45, session_date=stop),
    ])
    with timezone.override(zone):
        save_recent([
            {"id": str(i), "name": "Song", "artists": "Band", "album": "Album",
             "played": stamp, "duration_ms": 180000}
            for i, stamp in enumerate([start, stop - timedelta(minutes=5), stop - timedelta(minutes=2), stop])
        ], user.pk)
        data = generate_wrapped(user, 2025).data
        totals = statistics.get_user_media(user, start, stop - timedelta(microseconds=1))[2:]
    assert data["music"]["plays"] == 3
    assert data["music"]["sessions"] == 2
    assert data["time_highlights"]["time"] == "36 min 00 s"
    minutes = data["recorded_minutes"] + data["estimated_minutes"] + data["music"]["ms"] // 60000
    assert (data["activity_count"], minutes) == totals == (3, 39)


def test_annual_music_moments_use_local_dates_and_shared_track_identity(django_user_model):
    user = django_user_model.objects.create_user(username="seasonal")
    song = {"master_metadata_track_name": "Repeat", "master_metadata_album_artist_name": "Singer",
            "ms_played": 60000}
    rows = [dict(song, ts=stamp) for stamp in (
        "2025-01-05T22:40:00Z", "2025-01-05T23:10:00Z", "2025-01-06T00:00:00Z",
        "2025-03-03T08:00:00Z", "2025-06-02T08:00:00Z", "2025-09-01T08:00:00Z",
    )]
    rows[2]["spotify_track_uri"] = "spotify:track:abc"
    rows.extend(dict(song, master_metadata_track_name=f"Other {n}", ts=f"2025-01-08T11:{n:02}:00Z")
                for n in range(10))
    import_rows(rows, user.pk)
    with timezone.override(ZoneInfo("Europe/Madrid")):
        result = generate_wrapped(user, 2025).data
    music_data = result["music"]
    moments = music_data["moments"]
    assert result["obsessions"][0]["title"] == "Singer"
    assert result["obsessions"][0]["value"] == "13 plays"
    assert result["obsessions"][0]["dates"] == "Jan 5 – Jan 8"
    assert [era["quarter"] for era in result["eras"]] == [1, 2, 3]
    assert result["eras"][0]["leaders"][0]["title"] == "Singer"
    assert result["eras"][0]["value"] == "14 min 00 s"
    assert "quarter_artists" not in music_data
    assert music_data["plays"] == 16
    assert music_data["tracks"] == 11
    assert music_data["longest_session_plays"] == 10
    assert music_data["longest_session_artist"] == "Singer"
    assert music_data["regulars"] == [{"name": "Singer", "months": 4}]
    assert music_data["playlist"][0]["url"] == "https://open.spotify.com/track/abc"
    assert music_data["playlist"][1]["url"] == "https://open.spotify.com/search/Other%200%20Singer"
    assert len(music_data["playlist"]) == 11
    assert moments["daily"]["day"] == "Jan 06"
    assert moments["daily"]["plays"] == 2
    assert result["activity_count"] == music_data["sessions"]
    assert moments["weekly"]["week"] == "Jan 06"
    assert moments["weekly"]["plays"] == 2
    assert moments["months"] == 4
    assert moments["share"] == 93.8
    assert moments["return"]["days"] == 91
    assert [row["season"] for row in moments["seasons"]] == ["Winter", "Spring", "Summer", "Autumn"]
    assert all(row["title"] == "Repeat" for row in moments["seasons"])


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
                 dict(row, ts="2025-12-31T23:00:00Z", ms_played=40000)], user.pk)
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
        page = client.get(reverse("wrapped_year", args=[2025])).content
        for heading in (b"Your soundtrack", b"Artist of the year", b"Your top 5",
                        b"Month by month", b"Listening habits"):
            assert b"<h2>" + heading + b"</h2>" in page
        assert page.count(b' data-wrapped-slide="Music"') == 8
        assert b"On repeat" in page and b"Your year in songs" in page
        assert b"https://open.spotify.com/track/abc" in page
        assert b'Yamtrack-Music-Wrapped-2025.png' in page
        assert b'Yamtrack-Wrapped-2025.png' in page
        card = page.split(b'class="scene music-story sound-card"', 1)[1].split(b">", 1)[0]
        assert b'data-music-card' in card
        assert 'data-time="≈ 1 min 00 s"'.encode() in card
        assert b'data-track="Song A"' in card
        assert b"Rank monthly tracks by" in page
        recap.data = {"original": 1}
        recap.save()
        url = reverse("wrapped_music", args=[2025])
        preview = client.get(url)
        assert preview.content.count(b' data-wrapped-slide="Music"') == 8
        assert b"Your year in songs" in preview.content
        assert b'data-resume="' not in preview.content
        assert b'Yamtrack-Music-Wrapped-2025.png' in preview.content
        assert b'Yamtrack-Wrapped-2025.png' not in preview.content
        recap.refresh_from_db()
        assert recap.data == {"original": 1}
        client.post(url, {"preview": preview.context["preview"]})
        recap.refresh_from_db()
        assert recap.data["original"] == 1
        assert recap.data["music"]["plays"] == 2
        assert recap.backups.get().data == {"original": 1}
        client.post(url, {"preview": preview.context["preview"]})
        assert recap.backups.count() == 1
        client.force_login(other)
        assert client.get(url).status_code == 404


def test_full_review_backup_and_restore(client, django_user_model):
    user = django_user_model.objects.create_user(username="rebuild")
    other = django_user_model.objects.create_user(username="other-review")
    client.force_login(user)
    recap = generate_wrapped(user, 2025)
    original, created = recap.data, recap.generated_at
    recap.period_end = datetime(2025, 12, 27).date()
    recap.save(update_fields=["period_end"])
    import_rows([{"endTime": "2025-12-31 12:00", "trackName": "Song",
                  "artistName": "Band", "msPlayed": 60000}], user.pk)
    url = reverse("wrapped_rebuild", args=[2025])
    assert client.get(url).status_code == 405
    with patch("integrations.spotify._request") as spotify:
        target = client.post(url).url
        page = client.get(target)
        assert b"Replace full Wrapped" in page.content
        assert page.context["data"]["music"]["plays"] == 1
        assert page.context["data"]["activity_count"] == 1
        assert page.context["recap"].period_end.isoformat() == "2025-12-31"
        token = page.context["review"]["confirm"]
        client.post(target, {"confirm": "invalid"})
        recap.refresh_from_db()
        assert recap.data == original
        assert not recap.backups.exists()
        client.post(target, {"confirm": token})
        recap.refresh_from_db()
        rebuilt = recap.data
        assert recap.period_end.isoformat() == "2025-12-31"
        assert rebuilt["activity_count"] == 1
        assert b"Your music card" in client.get(reverse("wrapped_year", args=[2025])).content
        spotify.assert_not_called()
    backup = recap.backups.get()
    assert backup.period_end.isoformat() == "2025-12-27"
    assert backup.data == original
    assert backup.generated_at == created
    restore = reverse("wrapped_backup", args=[2025, backup.pk])
    restore_page = client.get(restore)
    assert b"Restore backup" in restore_page.content
    client.post(restore, {"confirm": restore_page.context["review"]["confirm"]})
    recap.refresh_from_db()
    assert recap.data == original
    assert recap.generated_at == created
    assert recap.period_end.isoformat() == "2025-12-27"
    assert recap.backups.latest("pk").period_end.isoformat() == "2025-12-31"
    assert recap.backups.latest("pk").data == rebuilt
    client.post(target, {"confirm": token})
    recap.refresh_from_db()
    assert recap.data == original
    assert recap.backups.count() == 2
    client.force_login(other)
    assert client.get(restore).status_code == 404
    assert client.get(target).status_code == 404
    assert client.post(url).status_code == 404


def test_pending_review_and_concurrent_edit(client, django_user_model):
    user = django_user_model.objects.create_user(username="pending-review")
    client.force_login(user)
    recap = generate_wrapped(user, 2025)
    url = reverse("wrapped_rebuild", args=[2025])
    with patch("app.views_music.prepare_recap_review.delay") as enqueue:
        target = client.post(url).url
        assert client.post(url).url == target
        enqueue.assert_called_once()
        assert b"Preparing Wrapped" in client.get(target).content
    from app.tasks import prepare_recap_review

    prepare_recap_review(*enqueue.call_args.args)
    token = client.get(target).context["review"]["confirm"]
    recap.data["music"] = {"time": "10 min"}
    recap.save(update_fields=["data"])
    client.post(target, {"confirm": token})
    recap.refresh_from_db()
    assert recap.data["music"]["time"] == "10 min"
    assert not recap.backups.exists()


@pytest.mark.parametrize(("hours", "profile"), [
    ({0: 35, 6: 34, 12: 31}, "Night owl"),
    ({0: 34, 6: 33, 12: 33}, "All-round listener"),
    ({0: 50, 18: 50}, "All-round listener"),
])
def test_listening_profile(hours, profile):
    day = timezone.localdate()
    habits = music._annual_habits({day: sum(hours.values())}, hours)
    assert habits["profile"] == profile
    assert habits["streak"]["days"] == 1


def test_annual_music_habits_and_artist(django_user_model):
    user = django_user_model.objects.create_user(username="habits")
    row = {"trackName": "Song", "artistName": "Singer", "msPlayed": 60000}
    import_rows([
        dict(row, endTime="2025-01-30 23:30"),
        dict(row, endTime="2025-01-31 23:30", msPlayed=120000),
        dict(row, endTime="2025-01-31 23:35", trackName="Other"),
        dict(row, endTime="2025-02-04 11:00", artistName="Band", msPlayed=100000),
    ], user.pk)
    with timezone.override(ZoneInfo("Europe/Madrid")):
        recap = generate_wrapped(user, 2025).data
        data = recap["music"]
    assert data["monthly_ms"] == [60000, 280000] + [0] * 10
    assert sum(data["monthly_ms"]) == data["ms"]
    assert recap["months"][0]["activities"] == {"music": 1}
    assert recap["months"][1]["activities"] == {"music": 2}
    assert sum(row["count"] for row in recap["months"]) == data["sessions"] == 3
    assert data["active_days"] == 3
    assert data["streak"] == {"days": 2, "start": "2025-01-31", "end": "2025-02-01"}
    assert data["record_day"] == {"date": "2025-02-01", "time": "3 min 00 s"}
    assert data["longest_session_date"] == "2025-02-01"
    assert data["profile"] == "Night owl"
    assert [b["share"] for b in data["periods"]] == [70.6, 0, 29.4, 0]
    assert data["favorite_artist"]["share"] == 70.6
    assert [r["name"] for r in data["favorite_artist"]["tracks"]] == ["Song", "Other"]
    february = data["months"][1]
    assert february["artist"] == "Singer"
    assert february["time"] == "4 min 40 s"
    assert february["ms"][0]["name"] == "Song"


def test_music_coverage_and_zero_time(django_user_model):
    from datetime import UTC, datetime

    user = django_user_model.objects.create_user(username="coverage")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = datetime(2026, 12, 28, tzinfo=UTC)
    row = {"trackName": "Song", "artistName": "Singer", "msPlayed": 30000}
    import_rows([
        dict(row, endTime="2025-12-22 12:00"),
        dict(row, endTime="2025-01-03 12:00", msPlayed=0),
        dict(row, endTime="2026-01-03 12:00"),
        dict(row, endTime="2026-07-01 12:00", msPlayed=0),
        dict(row, endTime="2026-12-20 12:00"),
    ], user.pk)
    summary = music.summary(user, start, end, annual=True)
    assert "previous" not in summary
    assert "discoveries" not in summary
    assert "artist_discovery" not in summary
    assert "artist_evolution" not in summary
    assert summary["plays"] == summary["sessions"] == 2
    assert summary["ms"] == 60000
    import_rows([dict(row, endTime="2025-01-04 12:00")], user.pk)
    assert music.summary(user, start, end, annual=True)["previous"]["plays"] == 2
    import_rows([dict(row, endTime="2026-09-10 12:00", artistName="New")], user.pk)
    assert music.summary(user, start, end, annual=True)["discoveries"] == [{"name": "New", "time": "30 s"}]
    import_rows([dict(row, endTime="2026-09-11 12:00", artistName=" NEW ")], user.pk)
    summary = music.summary(user, start, end, annual=True)
    group = summary["artist_discovery"]
    assert (group["new"], group["total"], group["title"].casefold()) == (1, 2, "new")
    assert summary["discoveries"][0]["time"] == "1 min 00 s"
    import_rows([dict(row, endTime="2026-09-12 12:00", artistName="New")], user.pk)
    change = music.summary(user, start, end, annual=True)["artist_evolution"]
    assert not change["retained"]
    assert change["before"]["title"] == "Singer"
    assert change["now"]["title"].casefold() == "new"
    assert change["now"]["value"] == "1 min 30 s"
    assert "art_uri" not in change["now"]


def test_music_rankings_resolve_only_unique_matches(django_user_model):
    from datetime import UTC, datetime

    user = django_user_model.objects.create_user(username="matched")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = datetime(2026, 12, 28, tzinfo=UTC)
    import_rows([{"endTime": "2026-02-01 12:00", "trackName": "song",
                  "artistName": "Singer", "msPlayed": 40000}], user.pk)
    api = {"name": "Song", "artists": "Singer", "album": "Album", "duration_ms": 180000}
    save_recent([dict(api, id="abc", played=datetime(2026, 2, 2, tzinfo=UTC))], user.pk)
    for annual in (True, False):
        summary = music.summary(user, start, end, annual=annual)
        assert summary["tracks"] == 1
        assert summary["plays"] == 2
        assert summary["time"] == "3 min 40 s"
        assert summary["rankings"]["plays"]["Tracks"][0]["url"].endswith("/abc")
        if annual:
            assert summary["months"][0]["ms"][0]["plays"] == 2
    save_recent([dict(api, id="xyz", played=datetime(2026, 2, 3, tzinfo=UTC))], user.pk)
    summary = music.summary(user, start, end, annual=True)
    assert summary["tracks"] == 3
    assert summary["plays"] == 3
