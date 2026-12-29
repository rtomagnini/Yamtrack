"""Plex image downloads and local, authenticated playback of episode stills."""
# ruff: noqa: D103, S101, S105, PLR2004

from dataclasses import replace
from io import BytesIO
from unittest.mock import patch

import pytest
import requests
from PIL import Image

from app.models import Item, MediaTypes, Season, Sources
from app.providers import manual
from integrations.models import PlexEpisodeThumbnail
from integrations.plex_library import PlexError, PlexLibraryClient
from integrations.plex_thumbnails import store_thumbnail

pytestmark = pytest.mark.django_db


@pytest.fixture
def item(settings):
    for kind in (MediaTypes.TV, MediaTypes.SEASON, MediaTypes.EPISODE):
        row = Item.objects.create(
            media_id="1",
            media_type=kind,
            source=Sources.MANUAL,
            title="Show",
            season_number=1 if kind != MediaTypes.TV else None,
            episode_number=2 if kind == MediaTypes.EPISODE else None,
            image=settings.IMG_NONE,
        )
    return row


def response(payload, status=200):
    result = requests.Response()
    result.status_code = status
    result.raw = BytesIO(payload)
    return result


@pytest.fixture
def plex(settings):
    settings.PLEX_SERVER_URL = "http://plex:32400"
    settings.PLEX_TOKEN = "private-token"
    api = PlexLibraryClient()
    with patch("integrations.plex_library.requests.request") as http:
        http.return_value = response(
            b'{"MediaContainer":{"Metadata":[{"type":"episode","ratingKey":"7",'
            b'"parentIndex":1,"index":2,"grandparentTitle":"Show",'
            b'"thumb":"/library/metadata/7/thumb/1?X-Plex-Token=secret"}]}}',
        )
        episode = api.episode(7)
        http.reset_mock()
        data = BytesIO()
        exif = Image.Exif()
        exif[270] = "Private caption"
        Image.new("RGB", (1280, 720), "purple").save(data, "PNG", exif=exif)
        http.return_value = response(data.getvalue())
        yield api, episode, http


def image_url():
    return manual.episode("1", 1, 2)["image"]


def test_local_still(plex, item, client, django_user_model, settings):
    api, episode, http = plex
    assert store_thumbnail(api, episode, item)
    assert not store_thumbnail(api, episode, item)
    http.assert_called_once_with(
        "GET",
        "http://plex:32400/library/metadata/7/thumb/1",
        headers={
            "X-Plex-Token": settings.PLEX_TOKEN,
            "Accept": "image/jpeg, image/png, image/webp",
        },
        stream=True,
        allow_redirects=False,
        timeout=(5, 15),
    )
    url = image_url()
    assert url.startswith("/plex/thumbnail/")
    assert "secret" not in url
    assert client.get(url).status_code == 302
    client.force_login(django_user_model.objects.create_user(username="viewer"))
    saved = client.get(url)
    assert saved["Content-Type"] == "image/jpeg"
    assert "private" in saved["Cache-Control"]
    with Image.open(BytesIO(saved.content)) as image:
        assert image.size == (640, 360)
        assert image.format == "JPEG"
        assert not image.getexif()
    http.assert_called_once()
    season = Season(item=Item.objects.get(media_type=MediaTypes.SEASON))
    assert season.get_episode_item(2, manual.season("1", 1)).image == settings.IMG_NONE
    item.delete()
    assert client.get(url).status_code == 404


def test_refresh(plex, item):
    api, episode, http = plex
    assert store_thumbnail(api, episode, item)
    url = image_url()
    updated = replace(episode, thumbnail="/library/metadata/7/thumb/2")
    http.return_value = response(b"not an image")
    with pytest.raises(PlexError):
        store_thumbnail(api, updated, item)
    assert image_url() == url
    data = BytesIO()
    Image.new("RGB", (320, 180)).save(data, "JPEG")
    http.return_value = response(data.getvalue())
    assert store_thumbnail(api, updated, item)
    assert image_url() != url
    assert PlexEpisodeThumbnail.objects.count() == 1


def test_skips_custom_and_missing(plex, item):
    api, episode, http = plex
    assert not store_thumbnail(api, replace(episode, thumbnail=None), item)
    item.image = "https://example.com/custom.jpg"
    item.save()
    assert not store_thumbnail(api, episode, item)
    assert image_url() == item.image
    http.assert_not_called()


@pytest.mark.parametrize("path", ["https://other/thumb", "/library/metadata/8/thumb"])
def test_wrong_target(plex, item, path):
    api, episode, http = plex
    with pytest.raises(PlexError):
        store_thumbnail(api, replace(episode, thumbnail=path), item)
    with pytest.raises(PlexError):
        store_thumbnail(api, replace(episode, episode_number=3), item)
    http.assert_not_called()


@pytest.mark.parametrize("limit", ["MAX_DOWNLOAD", "MAX_PIXELS", "MAX_JPEG"])
def test_limits(plex, item, monkeypatch, limit):
    api, episode, _ = plex
    monkeypatch.setattr(f"integrations.plex_thumbnails.{limit}", 1)
    with pytest.raises(PlexError):
        store_thumbnail(api, episode, item)
    assert not PlexEpisodeThumbnail.objects.exists()


@pytest.mark.parametrize("status", [302, 401, 404, 500])
def test_failure(plex, item, status):
    api, episode, http = plex
    http.return_value = response(b"secret", status)
    with pytest.raises(PlexError, match=f"HTTP {status}"):
        store_thumbnail(api, episode, item)
    assert http.return_value.raw.closed
    assert not PlexEpisodeThumbnail.objects.exists()
