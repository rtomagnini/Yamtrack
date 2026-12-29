"""Download Plex stills only during import. Browsers use Yamtrack's local copy."""

# Errors contain only messages suitable for display.
# ruff: noqa: EM101, TRY003

import re
import uuid
from hashlib import sha256
from io import BytesIO

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from PIL import Image, ImageOps

from app.models import MediaTypes, Sources
from integrations.models import PlexEpisodeThumbnail
from integrations.plex_library import PlexError

MAX_DOWNLOAD = 6 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_JPEG = 256 * 1024


def _jpeg(response):
    raw = BytesIO()
    for chunk in response.iter_content(65536):
        if raw.tell() + len(chunk) > MAX_DOWNLOAD:
            raise PlexError("Plex: thumbnail download too large.")
        raw.write(chunk)
    with Image.open(raw, formats=["JPEG", "PNG", "WEBP"]) as image:
        if image.width * image.height > MAX_PIXELS:
            raise PlexError("Plex: thumbnail dimensions too large.")
        image.thumbnail((640, 640))
        result = BytesIO()
        ImageOps.exif_transpose(image).convert("RGB").save(result, "JPEG", quality=82)
        if result.tell() > MAX_JPEG:
            raise PlexError("Plex: encoded thumbnail too large.")
        return result.getvalue()


def _download(client, path):
    try:
        with client.request("GET", path, image=True) as response:
            if response.status_code != requests.codes.ok:
                raise PlexError("Plex: missing thumbnail.")
            return _jpeg(response)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise PlexError("Plex: cannot read episode thumbnail.") from None


def store_thumbnail(client, episode, item):
    """Update an already matched manual episode. Return whether a still changed."""
    if (
        not item.pk
        or item.source != Sources.MANUAL
        or item.media_type != MediaTypes.EPISODE
        or item.season_number != episode.season_number
        or item.episode_number != episode.episode_number
    ):
        raise PlexError("Plex: expected a matching manual episode.", permanent=True)
    path = episode.thumbnail
    if not path or (item.image and item.image != settings.IMG_NONE):
        return False
    if not re.fullmatch(r"/library/metadata/[0-9]+/thumb(?:/[0-9]+)?", path) or (
        path.split("/")[3] != episode.rating_key
    ):
        raise PlexError("Plex: invalid thumbnail path.", permanent=True)

    source = sha256(f"{client.url}{path}".encode()).hexdigest()
    copies = PlexEpisodeThumbnail.objects.filter(item=item)
    if not path.endswith("/thumb") and copies.filter(source_hash=source).exists():
        return False
    jpeg = _download(client, path)
    if (
        path.endswith("/thumb")
        and copies.filter(
            source_hash=source,
            jpeg=jpeg,
        ).exists()
    ):
        return False
    PlexEpisodeThumbnail.objects.update_or_create(
        item=item,
        defaults={"jpeg": jpeg, "source_hash": source, "version": uuid.uuid4()},
    )
    return True


@login_required
@require_safe
def thumbnail_view(_request, version):
    """Serve the versioned JPEG to authenticated catalog readers."""
    copy = get_object_or_404(PlexEpisodeThumbnail, version=version)
    return HttpResponse(
        bytes(copy.jpeg),
        content_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400, immutable"},
    )
