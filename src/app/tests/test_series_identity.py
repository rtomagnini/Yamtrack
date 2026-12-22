"""Cross-source Plex tracking and reporting."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from app import statistics
from app.models import TV, Episode, Item, Season, Status
from app.wrapped import generate_wrapped
from integrations.webhooks.plex import PlexWebhookProcessor

pytestmark = pytest.mark.django_db
STAMP = datetime(2025, 6, 1, 13, tzinfo=UTC)


def tracker(user, source, key, status, ref=None):
    fields = dict(source=source, media_id=key, title=source)
    item = Item.objects.create(media_type="tv", tmdb_id=ref, **fields)
    show = TV.objects.bulk_create([TV(user=user, item=item, status=status)])[0]
    fields["season_number"] = 2
    item = Item.objects.create(media_type="season", **fields)
    season = Season.objects.bulk_create(
        [Season(user=user, item=item, related_tv=show, status=status)]
    )[0]
    episode = Item.objects.create(
        media_type="episode", episode_number=3, runtime=30, **fields
    )
    return season, episode


@pytest.fixture
def library(django_user_model):
    user = django_user_model.objects.create_user(username="fan", plex_usernames="fan")
    tracker(
        django_user_model.objects.create_user(username="other"),
        "manual",
        "4",
        Status.IN_PROGRESS,
        "42",
    )
    old = tracker(user, "tmdb", "42", Status.DROPPED)
    current = tracker(user, "manual", "5", Status.IN_PROGRESS, "42")
    return user, old, current


def scrobble(user):
    PlexWebhookProcessor().process_payload(
        {
            "event": "media.scrobble",
            "Account": {"title": "fan"},
            "Metadata": {
                "type": "episode",
                "parentIndex": 2,
                "index": 3,
                "Grandparent": {"Guid": [{"id": "tmdb://42"}]},
                "Guid": [{"id": "tvdb://99"}],
            },
        },
        user,
    )


def test_plex_uses_local_numbering_and_user(library):
    user, old, (season, episode) = library
    with (
        patch("app.providers.tmdb.find", side_effect=AssertionError),
        patch("django.utils.timezone.now", return_value=STAMP),
    ):
        scrobble(user)
        scrobble(user)
    watch = Episode.objects.get()
    assert (watch.item, watch.related_season) == (episode, season)
    old[0].related_tv.refresh_from_db()
    assert old[0].related_tv.status == Status.DROPPED


def test_season_reference_and_blocked_trackers(library):
    user, _, (season, episode) = library
    Item.objects.filter(pk=season.related_tv.item_id).update(tmdb_id=None)
    Item.objects.filter(pk=season.item_id).update(tmdb_id="42")
    Season.objects.filter(pk=season.pk).update(status=Status.PAUSED)
    scrobble(user)
    assert not Episode.objects.exists()
    Season.objects.filter(pk=season.pk).update(status=Status.IN_PROGRESS)
    scrobble(user)
    assert Episode.objects.get().item == episode


def test_missing_episode_is_added_to_manual_without_reactivating_dropped_show(library):
    user, old, (_, episode) = library
    Item.objects.filter(pk=episode.pk).delete()
    scrobble(user)
    watch = Episode.objects.get()
    assert watch.item.source == "manual"
    assert (watch.item.season_number, watch.item.episode_number) == (2, 3)
    old[0].related_tv.refresh_from_db()
    assert old[0].related_tv.status == Status.DROPPED


def test_reports_merge_and_keep_replays(library):
    user, old, current = library
    Episode.objects.bulk_create(
        [
            Episode(
                related_season=season, item=item, end_date=STAMP + timedelta(days=day)
            )
            for (season, item), day in [(old, -1), (old, 0), (current, 0), (current, 1)]
        ]
    )
    rows, counts, plays, minutes = statistics.get_user_media(user, None, None)
    assert (counts["tv"], plays, minutes) == (3, 3, 90)
    status = statistics.get_status_distribution(rows, user)
    assert {r["label"]: r["total"] for r in status["datasets"] if r["total"]} == {
        Status.IN_PROGRESS: 1
    }
    modes = statistics.category_rankings(user, rows, None, None)[0]["modes"]
    assert [[e["value"] for e in m["entries"]] for m in modes] == [[3], [90]]
    assert statistics.get_time_leaders(user, None, None)[0]["minutes"] == 90
    assert statistics.timeline_page(user, None, None, "", 1)[1].paginator.count == 3
    data = generate_wrapped(user, 2025).data
    assert (data["activity_count"], data["estimated_minutes"]) == (3, 90)
    assert data["revisits"]["count"] == 2
    assert [r["title"] for r in data["series"]["by_time"]] == ["manual"]
    assert Episode.objects.count() == 4


def test_return_to_tmdb(library):
    user, (season, episode), (manual, manual_episode) = library
    TV.objects.filter(pk=manual.related_tv_id).update(status=Status.DROPPED)
    TV.objects.filter(pk=season.related_tv_id).update(status=Status.IN_PROGRESS)
    Season.objects.filter(pk=season.pk).update(status=Status.IN_PROGRESS)
    metadata = {
        "title": "tmdb",
        "image": "",
        "season/2": {
            "image": "",
            "episodes": [{"episode_number": 3, "runtime": 30}],
        },
    }
    with (
        patch("app.providers.tmdb.tv_with_seasons", return_value=metadata),
        patch(
            "app.providers.services.get_media_metadata",
            side_effect=lambda kind, *_: metadata["season/2"]
            if kind == "season"
            else metadata,
        ),
    ):
        scrobble(user)
    assert Episode.objects.get().item == episode
    Episode.objects.bulk_create(
        [Episode(related_season=manual, item=manual_episode, end_date=STAMP)]
    )
    rows = statistics.media_querysets(user, None, None)
    (entry,) = statistics.category_rankings(user, rows, None, None)[0]["modes"][0][
        "entries"
    ]
    assert (entry["title"], entry["value"]) == ("tmdb", 2)


def test_resolved_show_keeps_plex_numbering(library):
    user, _, (season, episode) = library
    processor = PlexWebhookProcessor()
    with patch.object(processor, "_find_tv_media_id", return_value=(42, 4, 17)):
        processor._process_tv(
            {"event": "media.scrobble", "Metadata": {"parentIndex": 2, "index": 3}},
            user,
            {"tmdb_id": "5678"},
        )
    assert Episode.objects.get().item == episode


def test_both_active_use_manual_and_ignore_play_start(library):
    user, (season, _), (manual, episode) = library
    TV.objects.filter(pk=season.related_tv_id).update(status=Status.IN_PROGRESS)
    Season.objects.filter(pk=season.pk).update(status=Status.IN_PROGRESS)
    processor = PlexWebhookProcessor()
    processor._process_tv(
        {"event": "media.play", "Metadata": {"parentIndex": 2, "index": 3}},
        user,
        {"series_id": "42"},
    )
    assert not Episode.objects.exists()
    scrobble(user)
    assert Episode.objects.get().related_season == manual


def test_unlisted_tmdb_episode_is_not_created(library):
    user, (season, _), (manual, _) = library
    TV.objects.filter(pk=manual.related_tv_id).update(status=Status.PAUSED)
    TV.objects.filter(pk=season.related_tv_id).update(status=Status.IN_PROGRESS)
    Season.objects.filter(pk=season.pk).update(status=Status.IN_PROGRESS)
    with patch("app.providers.tmdb.tv_with_seasons", return_value={"season/2": {"episodes": []}}):
        scrobble(user)
    assert not Episode.objects.exists()
