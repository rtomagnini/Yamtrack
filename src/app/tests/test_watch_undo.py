from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from app.models import TV, Episode, Item, Season, Status
from app.tests.test_views import _create_home_season


pytestmark = pytest.mark.django_db


@pytest.fixture
def viewer(client):
    user = get_user_model().objects.create_user(username="viewer")
    client.force_login(user)
    return user


def test_home_undo_targets_only_the_original_watch(client, viewer):
    season = _create_home_season(viewer, "55", [1, 2, 3], watched=(1,))
    response = client.post(reverse("progress_edit", args=["season", season.pk]), {
        "operation": "increase", "episode_number": 2, "home_section": "initial",
    })
    undo = reverse("undo_watch")
    data = {"token": response["X-Undo-Watch"]}
    original = season.episodes.get(item__episode_number=2)
    repeat = Episode.objects.create(
        item=original.item, related_season=season, end_date=timezone.now(),
    )
    client.force_login(get_user_model().objects.create_user(username="other"))
    assert client.post(undo, data).status_code == 404
    client.force_login(viewer)
    assert client.post(undo, {"token": "invalid"}).status_code == 400
    assert client.post(undo, data).status_code == 204
    assert client.post(undo, data).status_code == 404
    assert not season.episodes.filter(pk=original.pk).exists()
    assert season.episodes.filter(pk=repeat.pk).exists()
    assert season.episodes.count() == 2


def test_video_watch_and_undo_are_per_account_even_at_episode_999(client, viewer):
    fields = {"media_id": "73", "source": "youtube", "title": "Channel"}
    channel = Item.objects.create(**fields, media_type="youtube")
    year = Item.objects.create(**fields, media_type="season", season_number=2026)
    video = Item.objects.create(
        **fields, media_type="episode", season_number=2026, episode_number=999,
    )
    other = get_user_model().objects.create_user(username="other")
    for user in (viewer, other):
        tv = TV.objects.bulk_create([TV(user=user, item=channel, status=Status.IN_PROGRESS)])[0]
        season = Season.objects.bulk_create([
            Season(user=user, item=year, related_tv=tv, status=Status.IN_PROGRESS),
        ])[0]
    existing = Episode.objects.create(item=video, related_season=season, end_date=timezone.now())
    url = reverse("youtubes")
    assert list(client.get(url).context["videos"]) == [video]
    with patch("app.views.queue_watched") as sync:
        response = client.post(reverse("episode_save"), {
            "source": "youtube", "media_id": "73", "season_number": 2026, "episode_number": 999,
        }, HTTP_HX_REQUEST="true")
        assert b"data-video-card" in response.content
        sync.assert_called_once_with(video, viewer)
        assert not client.get(url).context["videos"]
        result = client.post(reverse("undo_watch"), {"token": response["X-Undo-Watch"]})
        assert result.status_code == 204
        sync.assert_called_with(video, viewer, deleted=True)
    assert list(client.get(url).context["videos"]) == [video]
    assert Episode.objects.get(item=video) == existing


def test_undo_skip_does_not_restore_a_later_skip(client, viewer):
    season = _create_home_season(viewer, "57", [1, 2, 3], watched=(1,))
    url = reverse("episode_skip", args=[season.pk])
    skip = {"episode_number": 2, "skip_action": "skip"}
    first = client.post(url, skip).json()["skip_id"]
    assert client.post(url, skip).json()["skip_id"] is None
    restore = {"episode_number": 2, "skip_action": "restore", "skip_id": first}
    assert client.post(url, restore).status_code == 200
    assert not season.skipped_episodes.exists()
    second = client.post(url, skip).json()["skip_id"]
    assert second != first
    assert client.post(url, restore).status_code == 409
    assert season.skipped_episodes.filter(pk=second).exists()
    assert season.episodes.count() == 1
