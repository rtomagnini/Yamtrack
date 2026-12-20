"""Import extended Spotify history independently of the Web API."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.utils import timezone

from integrations.models import SpotifyListen

TRACK_FIELDS = (
    "spotify_track_uri", "master_metadata_track_name",
    "master_metadata_album_artist_name", "master_metadata_album_album_name",
)
NON_MUSIC = (
    "episode_name", "spotify_episode_uri", "audiobook_title",
    "audiobook_uri", "audiobook_chapter_uri",
)
FIELDS = ("ts", "ms_played", "skipped", *TRACK_FIELDS, *NON_MUSIC)


def _track(row, user_id):
    if any(row.get(name) for name in NON_MUSIC):
        return None
    ended = datetime.fromisoformat(row["ts"])
    if ended.utcoffset() is None:
        raise ValueError
    ended = ended.astimezone(UTC)
    ms = row["ms_played"]
    skipped = row.get("skipped")
    if type(ms) is not int or not 0 <= ms <= 2147483647 or (skipped is not None and type(skipped) is not bool):
        raise ValueError
    uri, title, artist, album = [
        row.get(key) if row.get(key) is not None else "" for key in TRACK_FIELDS
    ]
    if any(not isinstance(s, str) or "\x00" in s for s in (uri, title, artist, album)):
        raise ValueError
    if not title.strip() or len(uri) > 128:
        raise ValueError
    identity = [uri or [title, artist, album], ended.isoformat(), ms]
    return SpotifyListen(
        user_id=user_id, ended_at=ended, uri=uri, title=title, artist=artist, album=album,
        ms_played=ms, skipped=skipped,
        fingerprint=hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
    )


def _matching_keys(track):
    second = int(track.ended_at.timestamp())
    return (track.uri, second), (track.title.casefold(), track.artist.casefold(), second)


def _overlap(user_id, tracks, *, from_api):
    times = [track.ended_at for track in tracks]
    return SpotifyListen.objects.filter(
        user_id=user_id, from_api=from_api,
        ended_at__range=(min(times) - timedelta(seconds=1), max(times) + timedelta(seconds=1)),
    ).only("uri", "title", "artist", "ended_at", "duration_ms")


def save_recent(tracks, user_id):
    """Called under the same user lock as the JSON import."""
    pending = []
    for item in tracks:
        uri = "spotify:track:" + item["id"]
        played = item["played"].astimezone(UTC)
        pending.append(SpotifyListen(
            user_id=user_id, from_api=True, ended_at=played, uri=uri,
            title=item["name"], artist=item["artists"], album=item["album"],
            ms_played=0, duration_ms=item["duration_ms"] or None,
            fingerprint=hashlib.sha256(f"api:{uri}:{played.isoformat()}".encode()).hexdigest(),
        ))
    if not pending:
        return
    lengths = {row.uri: row.duration_ms for row in pending if row.duration_ms}
    if lengths:
        SpotifyListen.objects.filter(
            models.Q(duration_ms=None) | models.Q(duration_ms=0), user_id=user_id, uri__in=lengths,
        ).update(duration_ms=models.Case(*[
            models.When(uri=uri, then=models.Value(ms)) for uri, ms in lengths.items()
        ]))
    known = set()
    for row in _overlap(user_id, pending, from_api=False).iterator():
        uri_key, name_key = _matching_keys(row)
        known.add(uri_key if row.uri else name_key)
    SpotifyListen.objects.bulk_create(
        [row for row in pending if known.isdisjoint(_matching_keys(row))], ignore_conflicts=True,
    )


def _replace_estimates(user_id, tracks):
    if not tracks:
        return
    official = {}
    for row in tracks:
        uri_key, name_key = _matching_keys(row)
        official[uri_key if row.uri else name_key] = row
    estimates = _overlap(user_id, tracks, from_api=True)
    matched = []
    for row in estimates.iterator():
        uri_key, name_key = _matching_keys(row)
        match = official.get(uri_key) or official.get(name_key)
        if match:
            match.duration_ms = row.duration_ms
            matched.append(row.pk)
    for start in range(0, len(matched), 500):
        estimates.filter(pk__in=matched[start:start + 500]).delete()


def import_rows(rows, user_id):
    tracks = {}
    errors = excluded = duplicates = 0
    for row in rows:
        try:
            track = _track(row, user_id)
        except (KeyError, ValueError, TypeError, OverflowError):
            errors += 1
            continue
        if track is None:
            excluded += 1
        elif track.fingerprint in tracks:
            duplicates += 1
        else:
            tracks[track.fingerprint] = track

    added = 0
    dates = [timezone.localdate(track.ended_at) for track in tracks.values()]
    keys = list(tracks)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user_id)
        _replace_estimates(user_id, tracks.values())
        for start in range(0, len(keys), 500):
            batch = keys[start:start + 500]
            existing = set(SpotifyListen.objects.filter(
                user_id=user_id, fingerprint__in=batch,
            ).values_list("fingerprint", flat=True))
            new = [tracks[key] for key in batch if key not in existing]
            lengths = dict(SpotifyListen.objects.filter(
                user_id=user_id, uri__in={row.uri for row in new if row.uri}, duration_ms__gt=0,
            ).values_list("uri", "duration_ms").distinct())
            for row in new:
                row.duration_ms = row.duration_ms or lengths.get(row.uri)
            SpotifyListen.objects.bulk_create(new, batch_size=500)
            added += len(new)
            duplicates += len(existing)
    coverage = f"{min(dates)} – {max(dates)} · " if dates else ""
    return f"{coverage}{added} added · {duplicates} duplicates · {excluded} non-music · {errors} errors"
