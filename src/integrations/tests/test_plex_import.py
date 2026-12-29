"""Exercise Plex library events independently of playback."""
# ruff: noqa: D103, S101, S105, PLR2004

import json
from datetime import date
from io import BytesIO
from unittest.mock import patch

import pytest
import requests
from django.urls import reverse
from PIL import Image

from app.models import TV, Episode, Item, Season, Status
from app.providers import manual
from integrations.models import PlexEpisodeThumbnail, PlexImportSettings
from integrations.tasks import import_plex_episode

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(django_user_model, settings):
    settings.PLEX_SERVER_URL = "http://plex:32400"
    settings.PLEX_TOKEN = "private"
    return django_user_model.objects.create_user(
        username="fan",
        token="test-token",  # noqa: S106
        plex_usernames="fan",
    )


def track(owner, key="1", status=Status.IN_PROGRESS, ref="6809"):
    item = Item.objects.create(
        media_id=key,
        source="manual",
        media_type="tv",
        title="El Hormiguero",
        tmdb_id=ref,
        image="https://example.com/poster.jpg",
    )
    show = TV.objects.bulk_create([TV(user=owner, item=item, status=status)])[0]
    prefs, _ = PlexImportSettings.objects.get_or_create(
        user=owner,
        defaults={"enabled": True},
    )
    prefs.shows.add(show)
    return show


def post(client, **changes):
    payload = {
        "event": "library.new",
        "Server": {"uuid": "local"},
        "Metadata": {"type": "episode", "ratingKey": "114269", "index": 999},
        **changes,
    }
    return client.post(
        reverse("plex_webhook", args=["test-token"]),
        {"payload": json.dumps(payload)},
    )


@pytest.fixture
def plex():
    metadata = {
        "type": "episode",
        "ratingKey": "114269",
        "title": "Luis Fonsi",
        "parentIndex": 21,
        "index": 57,
        "duration": 2730000,
        "originallyAvailableAt": "2026-12-17",
        "thumb": "/library/metadata/114269/thumb/123",
        "Media": [{"Part": [{"file": "/El Hormiguero {tmdb-6809}/S21E57.mp4"}]}],
    }

    def request(method, url, **kwargs):
        assert method == "GET"
        assert kwargs["allow_redirects"] is False
        result = requests.Response()
        result.status_code = 200
        if url.endswith("/thumb/123"):
            data = BytesIO()
            Image.new("RGB", (320, 180)).save(data, "JPEG")
            result.raw = BytesIO(data.getvalue())
            return result
        if url == "http://plex:32400/":
            container = {"machineIdentifier": "local"}
        else:
            assert url == "http://plex:32400/library/metadata/114269"
            container = {"Metadata": [metadata]}
        result.raw = BytesIO(json.dumps({"MediaContainer": container}).encode())
        return result

    with patch("integrations.plex_library.requests.request", side_effect=request):
        yield metadata


@pytest.mark.usefixtures("plex")
def test_new_episode(client, owner):
    show = track(owner)
    for _ in range(2):
        assert post(client).status_code == 200
    assert Item.objects.count() == 3
    item = Item.objects.get(media_type="episode")
    assert (item.title, item.runtime, item.air_date) == (
        "Luis Fonsi",
        46,
        date(2026, 12, 17),
    )
    assert manual.episode("1", 21, 57)["image"].startswith("/plex/thumbnail/")
    assert PlexEpisodeThumbnail.objects.count() == 1
    assert not Episode.objects.exists()
    assert not Season.objects.exists()
    show.refresh_from_db()
    assert show.status == Status.IN_PROGRESS


@pytest.mark.usefixtures("plex")
def test_opt_in_and_pause(client, owner):
    show = track(owner)
    other = track(owner, key="2")
    PlexImportSettings.objects.all().delete()
    client.force_login(owner)
    page = reverse("integrations")
    url = reverse("plex_import_settings")
    html = client.get(page).content
    assert b"Auto-import new episodes" in html
    assert b"TMDB 6809" in html
    with patch.object(import_plex_episode, "delay") as queue:
        post(client)
        queue.assert_not_called()
    response = client.post(url, {"enabled": "on", "shows": [other.pk]})
    assert response.url == page + "#plex-import"
    prefs = PlexImportSettings.objects.get(user=owner)
    assert prefs.enabled
    assert list(prefs.shows.all()) == [other]
    post(client)
    assert Item.objects.get(media_type="episode").media_id == other.item.media_id
    assert not Item.objects.filter(
        media_type="season", media_id=show.item.media_id,
    ).exists()
    client.post(url, {"shows": [other.pk]})
    prefs.refresh_from_db()
    assert not prefs.enabled
    assert list(prefs.shows.all()) == [other]
    with patch("integrations.plex_library.requests.request") as http:
        import_plex_episode(owner.pk, "114269")
        http.assert_not_called()


def test_reject_invalid_settings(client, owner, django_user_model):
    show = track(owner)
    duplicate = track(owner, key="2")
    outsider = track(django_user_model.objects.create_user(username="other"), key="3")
    prefs = PlexImportSettings.objects.get(user=owner)
    prefs.shows.set([show])
    client.force_login(owner)
    url = reverse("plex_import_settings")
    for selection in ([], [outsider.pk], [show.pk, duplicate.pk], ["invalid"]):
        response = client.post(url, {"enabled": "on", "shows": selection})
        assert response.status_code == 302
        assert list(prefs.shows.all()) == [show]


@pytest.mark.usefixtures("plex")
def test_unselected_show(client, owner):
    excluded = track(owner)
    track(owner, key="2", ref="123")
    PlexImportSettings.objects.get(user=owner).shows.remove(excluded)
    assert post(client).status_code == 200
    assert not Item.objects.filter(media_type="episode").exists()


@pytest.mark.usefixtures("plex")
def test_keep_manual_fields(client, owner):
    track(owner, status=Status.PLANNING)
    item = Item.objects.create(
        media_id="1",
        source="manual",
        media_type="episode",
        title="Custom",
        season_number=21,
        episode_number=57,
        runtime=51,
        image="https://example.com/manual.jpg",
    )
    post(client, Account={"title": " FAN "})
    item.refresh_from_db()
    assert item.air_date == date(2026, 12, 17)
    assert item.runtime == 51
    assert item.title == "Custom"
    assert item.image == "https://example.com/manual.jpg"
    assert not PlexEpisodeThumbnail.objects.exists()
    assert TV.objects.get().status == Status.PLANNING


@pytest.mark.parametrize(
    "changes",
    [
        {"Account": {"title": "stranger"}},
        {"Metadata": {"type": "movie", "ratingKey": "114269"}},
        {"Metadata": {"type": "episode", "ratingKey": "../1"}},
        {"Server": {}},
    ],
)
def test_ignore(client, owner, changes):
    track(owner)
    with patch.object(import_plex_episode, "delay") as queue:
        assert post(client, **changes).status_code == 200
        queue.assert_not_called()


@pytest.mark.parametrize(
    "case",
    [
        "ambiguous",
        "other_user",
        "blocked",
        "no_id",
        "other_server",
        "conflict",
    ],
)
def test_no_match(case, client, owner, plex, django_user_model):
    if case == "other_user":
        track(django_user_model.objects.create_user(username="other"))
    else:
        track(owner, status=Status.DROPPED if case == "blocked" else Status.IN_PROGRESS)
    if case == "ambiguous":
        track(owner, key="2")
    if case == "no_id":
        plex.pop("Media")
    if case == "conflict":
        Item.objects.create(
            media_id="1",
            source="manual",
            media_type="season",
            season_number=21,
            title="Season",
            tmdb_id="999",
        )
    count = Item.objects.count()
    post(client, Server={"uuid": "remote" if case == "other_server" else "local"})
    assert Item.objects.count() == count
    assert not Episode.objects.exists()


@pytest.mark.usefixtures("plex")
def test_link_from_planned_season(client, owner):
    show = track(owner, ref=None)
    season = Item.objects.create(
        media_id="1",
        source="manual",
        media_type="season",
        season_number=21,
        tmdb_id="6809",
        title="Season 21",
    )
    Season.objects.bulk_create(
        [
            Season(user=owner, item=season, related_tv=show, status=Status.PLANNING),
        ],
    )
    assert post(client, Account={"title": "fan"}, Server={}).status_code == 200
    assert Item.objects.get(media_type="episode").episode_number == 57
    assert Season.objects.get().status == Status.PLANNING
    assert not Episode.objects.exists()


def test_indexing_retry(owner, plex):
    track(owner)
    thumb = plex.pop("thumb")
    with patch.object(import_plex_episode, "retry", side_effect=RuntimeError) as retry:
        with pytest.raises(RuntimeError):
            import_plex_episode(owner.pk, "114269")
        retry.assert_called_once()
    assert Item.objects.filter(media_type="episode").count() == 1
    plex["thumb"] = thumb
    import_plex_episode(owner.pk, "114269")
    assert Item.objects.filter(media_type="episode").count() == 1
    assert PlexEpisodeThumbnail.objects.count() == 1
