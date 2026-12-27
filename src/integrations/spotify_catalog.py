"""Enrich standard Spotify exports in the periodic worker, never on a page load."""

import hashlib
import re
from collections import defaultdict

from django.core.cache import cache
from django.db.models import Max, Sum

from integrations.imports.spotify import STANDARD_PREFIX
from integrations.models import SpotifyListen

DAY = 86400
BATCH = 3


def _normal(text):
    return " ".join(text.casefold().split())


def _standard(user_id):
    return SpotifyListen.objects.filter(
        user_id=user_id,
        fingerprint__startswith=STANDARD_PREFIX,
        ms_played__gt=0,
        uri="",
    ).exclude(artist="")


def _assign(user_id, title, artist, uri, album, duration):
    # Preserve the source fingerprint and actual play time for later imports.
    return (
        _standard(user_id)
        .filter(title=title, artist=artist)
        .update(
            uri=uri,
            album=album,
            duration_ms=duration or None,
        )
    )


def reuse_catalog(user_id):
    """Use only the user's own API/extended records as evidence for matching."""
    missing = _standard(user_id).values_list("title", "artist").distinct()
    if not missing.exists():
        return
    known = defaultdict(dict)
    detailed = SpotifyListen.objects.filter(
        user_id=user_id,
        uri__startswith="spotify:track:",
    ).exclude(fingerprint__startswith=STANDARD_PREFIX)
    for title, artist, uri, album, ms in (
        detailed.values_list(
            "title",
            "artist",
            "uri",
            "album",
            "duration_ms",
        )
        .distinct()
        .iterator()
    ):
        if not artist:
            continue
        for credit in {artist, artist.split(", ")[0]}:
            group = known[_normal(title), _normal(credit)]
            old_album, old_ms = group.get(uri, ("", None))
            group[uri] = album or old_album, ms or old_ms
    for title, artist in list(missing):
        options = known.get((_normal(title), _normal(artist)), {})
        if len(options) > 1:
            cache.set(_key(user_id, title, artist), True, 30 * DAY)
        if len(options) == 1:
            uri, (album, duration) = next(iter(options.items()))
            _assign(user_id, title, artist, uri, album, duration)


def _select(result, title, artist):
    tracks = result.get("tracks") or {}
    if tracks.get("next") or (tracks.get("total") or 0) > len(
        tracks.get("items") or []
    ):
        return None
    matches = {}
    for track in tracks.get("items") or []:
        if not track or _normal(track.get("name") or "") != _normal(title):
            continue
        credits = [a.get("name", "") for a in track.get("artists") or []]
        if not credits or _normal(artist) not in {
            _normal(credits[0]),
            _normal(", ".join(credits)),
        }:
            continue
        track_id = track.get("id") or ""
        if (
            re.fullmatch("[a-zA-Z0-9]{22}", track_id)
            and (track.get("duration_ms") or 0) > 0
        ):
            matches[track_id] = track
    return next(iter(matches.values())) if len(matches) == 1 else None


def _key(user_id, title, artist):
    digest = hashlib.sha256(f"{title}\0{artist}".encode()).hexdigest()
    return f"spotify:search:{user_id}:{digest}"


def _pending(user_id):
    # Rebuild periodically, and immediately after an import or a sync adds plays.
    last = SpotifyListen.objects.filter(user_id=user_id).aggregate(last=Max("pk"))[
        "last"
    ]
    key = f"spotify:catalog:{user_id}:{last}"
    queued = cache.get(key)
    if queued is None:
        reuse_catalog(user_id)
        candidates = (
            _standard(user_id)
            .values("title", "artist")
            .annotate(
                total=Sum("ms_played"),
            )
            .order_by("-total", "title", "artist")
        )
        queued = []
        chunk = {}
        for row in candidates.iterator():
            title, artist = row["title"], row["artist"]
            chunk[_key(user_id, title, artist)] = (title, artist)
            if len(chunk) == 100:
                excluded = cache.get_many(chunk)
                queued.extend(
                    (*pair, k) for k, pair in chunk.items() if k not in excluded
                )
                chunk.clear()
                if len(queued) >= 60:
                    break
        if chunk:
            excluded = cache.get_many(chunk)
            queued.extend((*pair, k) for k, pair in chunk.items() if k not in excluded)
        if not queued:
            cache.set(key, [], timeout=900)
            return []
    if not queued:
        return []
    if len(queued) <= BATCH:
        cache.delete(key)
    else:
        cache.set(key, queued[BATCH:], timeout=3600)
    return queued[:BATCH]


def enrich_history(connection):
    from integrations import spotify

    user_id = connection.user_id
    if cache.get("spotify:pause") or cache.get(f"spotify:search-disabled:{user_id}"):
        return
    batch = _pending(user_id)
    if not batch:
        return
    headers = None
    for title, artist, lookup in batch:
        query = f'track:"{title}" artist:"{artist}"'
        if len(query) > 250 or '"' in title or '"' in artist:
            cache.set(lookup, True, 30 * DAY)
            continue
        try:
            if headers is None:
                headers = {
                    "Authorization": "Bearer " + spotify._access_token(connection)
                }
            result = spotify._request(
                "GET",
                "https://api.spotify.com/v1/search",
                headers=headers,
                params={"q": query, "type": "track", "limit": 10},
            )
        except spotify.SpotifyError:
            failures = cache.get(lookup + ":failures", 0) + 1
            cache.set(lookup + ":failures", failures, 7 * DAY)
            cache.set(lookup, True, 7 * DAY if failures >= 3 else 900)
            if not cache.get("spotify:pause"):
                cache.set(f"spotify:search-disabled:{user_id}", True, 900)
            raise
        track = _select(result, title, artist)
        if not track:
            cache.set(lookup, True, 30 * DAY)
            continue
        album = track.get("album") or {}
        track_id = track["id"]
        _assign(
            user_id,
            title,
            artist,
            "spotify:track:" + track_id,
            album.get("name") or "",
            track["duration_ms"],
        )
        images = album.get("images") or []
        if images:
            cache.set(
                spotify._cover_key(user_id, track_id),
                images[-1]["url"],
                spotify.COVER_TTL,
            )


def queue_annual_artwork(connection):
    """Warm the current year's leading artists before Wrapped freezes the recap."""
    from django.utils import timezone

    from app import music
    from integrations import spotify

    if not cache.add(f"spotify:annual-art:{connection.user_id}", True, timeout=3600):
        return
    today = timezone.localdate()
    rows = music.listens(connection.user, music.midnight(today.replace(month=1, day=1)))
    rankings = {
        metric: {"Artists": music._rank(rows, ("artist",), metric)}
        for metric in ("plays", "ms")
    }
    spotify.ranking_covers(
        connection.user, rankings, spotify.recent_snapshot(connection.user)
    )
