"""Exercise Plex library events independently of playback."""
# ruff: noqa: D103, S101, S105, PLR2004

import json
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

import pytest
import requests
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from app.models import TV, Episode, Item, Season, Status
from app.providers import manual
from integrations.models import PlexEpisodeThumbnail, PlexImportSettings
from integrations.plex_library import PlexLibraryClient
from integrations.tasks import (
    import_plex_episode,
    schedule_plex_imports,
    sync_plex_library,
)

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
        media_type="season",
        media_id=show.item.media_id,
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


@pytest.fixture
def sync_url(client, owner):
    cache.clear()
    client.force_login(owner)
    yield reverse("plex_sync")
    cache.clear()


def test_backfill(client, owner, sync_url, plex):
    show = track(owner)
    track(owner, key="2", ref="123")
    PlexImportSettings.objects.filter(user=owner).update(enabled=False)
    assert b"Sync from Plex" in client.get(reverse("integrations")).content
    with patch(
        "integrations.plex_library.PlexLibraryClient.request",
        autospec=True,
    ) as request:

        def page(api, method, path, **kwargs):
            if path.endswith("/thumb/123"):
                return requests.request(
                    method,
                    api.url + path,
                    allow_redirects=False,
                    timeout=5,
                )
            if path == "/library/sections":
                body = {
                    "Directory": [
                        {"type": "movie", "key": "1"},
                        {"type": "show", "key": "4"},
                    ],
                }
            else:
                assert path == "/library/sections/4/all"
                params = kwargs["params"]
                if params["type"] == 2:
                    body = {
                        "Metadata": [
                            {"ratingKey": "5", "Guid": [{"id": "tmdb://6809"}]},
                        ],
                    }
                elif not params["X-Plex-Container-Start"]:
                    body = {"totalSize": 4, "Metadata": [plex]}
                else:
                    assert params["X-Plex-Container-Start"] == 1
                    second = dict(
                        plex,
                        ratingKey="8",
                        index=58,
                        grandparentRatingKey="5",
                        Media=[],
                    )
                    other = dict(
                        plex,
                        ratingKey="9",
                        index=59,
                        grandparentGuid="tmdb://123",
                        Media=[],
                    )
                    body = {
                        "totalSize": 4,
                        "Metadata": [second, other, dict(plex, ratingKey="10")],
                    }
            response = requests.Response()
            response.raw = BytesIO(json.dumps({"MediaContainer": body}).encode())
            return response

        request.side_effect = page
        data = {"shows": [show.pk]}
        result = client.post(sync_url, data, HTTP_HX_REQUEST="true")
        assert b"2 added" in result.content
        assert b"Sync complete" in client.get(sync_url).content
        assert PlexEpisodeThumbnail.objects.count() == 1
        assert not PlexImportSettings.objects.get(user=owner).enabled
        assert not Episode.objects.exists()
        assert not Season.objects.exists()
        assert Item.objects.filter(media_type="episode").count() == 2
        assert not Item.objects.filter(media_id="2", media_type="episode").exists()
        assert (
            b"2 unchanged"
            in client.post(sync_url, data, HTTP_HX_REQUEST="true").content
        )
        Item.objects.filter(media_type="episode", episode_number=57).update(
            runtime=None,
        )
        assert (
            b"1 updated" in client.post(sync_url, data, HTTP_HX_REQUEST="true").content
        )


def test_sync_access_and_lock(client, owner, sync_url, django_user_model):
    other = django_user_model.objects.create_user(username="other")
    foreign = track(other, key="2")
    show = track(owner)
    with patch("integrations.tasks.sync_plex_library.delay") as queue:
        for choices in ([], [foreign.pk], ["invalid"]):
            assert (
                b"alert"
                in client.post(
                    sync_url,
                    {"shows": choices},
                    HTTP_HX_REQUEST="true",
                ).content
            )
        queue.assert_not_called()
        for _ in range(2):
            assert client.post(sync_url, {"shows": [show.pk]}).status_code == 302
        queue.assert_called_once()
        assert b"Queued" in client.get(sync_url).content
        client.force_login(other)
        assert b"Queued" not in client.get(sync_url).content


def test_sync_failure_is_redacted(client, owner, sync_url):
    show = track(owner)
    with patch(
        "integrations.plex_library.requests.request",
        side_effect=requests.Timeout("secret"),
    ):
        client.post(sync_url, {"shows": [show.pk]})
    result = client.get(sync_url)
    assert b"cannot connect" in result.content
    assert b"secret" not in result.content
    assert b"Sync from Plex" in result.content


@pytest.mark.usefixtures("sync_url")
def test_interval_preferences(client, owner):
    show = track(owner)
    prefs = PlexImportSettings.objects.get(user=owner)
    assert prefs.interval == 0 and prefs.next_sync is None
    url = reverse("plex_import_settings")
    data = {"enabled": "on", "shows": [show.pk], "interval": "6"}
    before = timezone.now()
    client.post(url, data)
    prefs.refresh_from_db()
    assert (
        before + timedelta(hours=6)
        <= prefs.next_sync
        <= timezone.now() + timedelta(hours=6)
    )
    due = prefs.next_sync
    html = client.get(reverse("integrations")).content
    assert b"Every 6 hours" in html and b"Next check" in html
    client.post(url, data)
    client.post(url, {**data, "interval": "-1"})
    prefs.refresh_from_db()
    assert prefs.interval == 6 and prefs.next_sync == due
    client.post(url, {"shows": [show.pk], "interval": "6"})
    prefs.refresh_from_db()
    assert prefs.next_sync is None and prefs.interval == 6
    client.post(url, {**data, "interval": "0"})
    prefs.refresh_from_db()
    assert prefs.enabled and prefs.next_sync is None


def make_due(owner):
    show = track(owner)
    PlexImportSettings.objects.filter(user=owner).update(
        interval=1, next_sync=timezone.now(),
    )
    return show


@pytest.mark.usefixtures("plex")
def test_scheduled_backfill(client, owner, sync_url):
    show = make_due(owner)
    track(owner, key="2", ref="123", status=Status.PAUSED)
    episode = PlexLibraryClient().episode(114269)
    with patch.object(
        PlexLibraryClient, "episode_pages", return_value=[[episode]],
    ) as scan:
        schedule_plex_imports()
        schedule_plex_imports()
        scan.assert_called_once()
    item = Item.objects.get(media_type="episode")
    assert item.media_id == show.item.media_id
    assert not Episode.objects.exists()
    assert b"Scheduled" in client.get(sync_url).content
    assert PlexImportSettings.objects.get(user=owner).next_sync > timezone.now()


@pytest.mark.parametrize(
    "reason", ["paused", "disabled", "off", "future", "unconfigured"],
)
def test_not_due(owner, settings, reason):
    show = make_due(owner)
    if reason == "paused":
        TV.objects.filter(pk=show.pk).update(status=Status.PAUSED)
    elif reason == "unconfigured":
        settings.PLEX_TOKEN = ""
    else:
        changes = {
            "disabled": {"enabled": False},
            "off": {"interval": 0},
            "future": {"next_sync": timezone.now() + timedelta(days=1)},
        }
        PlexImportSettings.objects.filter(user=owner).update(**changes[reason])
    with patch.object(sync_plex_library, "delay") as queue:
        schedule_plex_imports()
        queue.assert_not_called()


def test_queued_schedule_cancelled(owner, client, sync_url):
    make_due(owner)
    with patch.object(sync_plex_library, "delay") as queue:
        schedule_plex_imports()
        schedule_plex_imports()
        queue.assert_called_once()
    PlexImportSettings.objects.filter(user=owner).update(interval=0)
    with patch("integrations.plex_library.requests.request") as http:
        sync_plex_library(*queue.call_args.args)
        http.assert_not_called()
    assert b"Skipped" in client.get(sync_url).content


def test_manual_run_defers_scheduled_check(owner, client, sync_url):
    show = make_due(owner)
    with patch.object(sync_plex_library, "delay") as queue:
        client.post(sync_url, {"shows": [show.pk]})
        schedule_plex_imports()
        queue.assert_called_once()
    due = PlexImportSettings.objects.get(user=owner).next_sync
    assert timezone.now() < due < timezone.now() + timedelta(minutes=6)
