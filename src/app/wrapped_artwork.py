"""Keep a small private collection of images without changing the saved JSON."""

from hashlib import sha256
from io import BytesIO
from time import monotonic
from urllib.parse import urlsplit

import requests
from django.urls import reverse
from PIL import Image, ImageOps

from app.models import WrappedArtwork

HOSTS = {
    "image.tmdb.org", "i.ytimg.com", "img.youtube.com", "yt3.ggpht.com",
    "yt3.googleusercontent.com", "images.igdb.com", "i.scdn.co",
    "is1-ssl.mzstatic.com", "cdn.myanimelist.net", "covers.openlibrary.org",
}
IMAGE_FIELDS = {"image", "background", "cover"}
MAX_IMAGES = 32


def _digest(url):
    return sha256(url.encode()).hexdigest()


def _images(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in IMAGE_FIELDS and isinstance(child, str) and child:
                yield child
            else:
                yield from _images(child)
    elif isinstance(value, list):
        for child in value:
            yield from _images(child)


def _trusted(url):
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and parts.netloc.lower() in HOSTS
    except ValueError:
        return False


def _download(url):
    with requests.get(url, stream=True, timeout=4, allow_redirects=False) as response:
        if response.status_code != 200:
            return None
        raw = BytesIO()
        for chunk in response.iter_content(65536):
            if raw.tell() + len(chunk) > 6 * 1024 * 1024:
                return None
            raw.write(chunk)
    with Image.open(raw, formats=["JPEG", "PNG", "WEBP"]) as image:
        if image.width * image.height > 16000000:
            return None
        image.thumbnail((960, 960))
        result = BytesIO()
        ImageOps.exif_transpose(image).convert("RGB").save(result, "JPEG", quality=82)
        if result.tell() <= 400000:
            return result.getvalue()
    return None


def archive(recap):
    data = recap.data
    music = data.get("music") or {}
    rankings = music.get("rankings", {}).get("ms", {})
    priority = [
        data.get("favorites"), rankings.get("Artists", [])[:1], rankings.get("Tracks", [])[:1],
        data.get("series"), data.get("counts"), data,
    ]
    sources = dict.fromkeys(url for url in _images(priority) if _trusted(url))
    existing = set(recap.artwork.values_list("source_hash", flat=True))
    deadline = monotonic() + 60
    for url in list(sources)[:MAX_IMAGES]:
        if monotonic() >= deadline:
            break
        digest = _digest(url)
        if digest in existing:
            continue
        try:
            jpeg = _download(url)
        except (requests.RequestException, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            continue
        if jpeg:
            WrappedArtwork.objects.get_or_create(
                recap=recap, source_hash=digest, defaults={"jpeg": jpeg},
            )


def local_artwork(recap):
    """Only fetch identifiers on the page request, never binary payloads."""
    copies = dict(recap.artwork.values_list("source_hash", "pk"))
    if not copies:
        return recap.data

    def replace(value):
        if isinstance(value, list):
            return [replace(child) for child in value]
        if isinstance(value, dict):
            result = {}
            for key, child in value.items():
                if key in IMAGE_FIELDS and isinstance(child, str) and (pk := copies.get(_digest(child))):
                    result[key] = reverse("wrapped_artwork", args=[recap.year, pk])
                else:
                    result[key] = replace(child)
            return result
        return value

    return replace(recap.data)
