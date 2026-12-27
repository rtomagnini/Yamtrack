"""Import standard and extended Spotify history alongside the Web API."""

import hashlib
import json
from collections import defaultdict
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
STANDARD_FIELDS = ("endTime", "artistName", "trackName", "msPlayed")
FIELDS = ("ts", "ms_played", "skipped", *TRACK_FIELDS, *NON_MUSIC, *STANDARD_FIELDS)
STANDARD_PREFIX = "std:"


def _track(row, user_id):
    if any(row.get(name) for name in NON_MUSIC):
        return None
    standard = "ts" not in row and "endTime" in row
    if standard:
        # Spotify's standard export has UTC timestamps with minute precision.
        ended = datetime.strptime(row["endTime"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        row = {
            "ts": ended.isoformat(), "ms_played": row["msPlayed"],
            "master_metadata_track_name": row["trackName"],
            "master_metadata_album_artist_name": row["artistName"],
        }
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
    fingerprint = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    if standard:
        # Preserve time precision without treating a missing URI as proof of format.
        fingerprint = STANDARD_PREFIX + fingerprint[len(STANDARD_PREFIX):]
    return SpotifyListen(
        user_id=user_id, ended_at=ended, uri=uri, title=title, artist=artist, album=album,
        ms_played=ms, skipped=skipped,
        fingerprint=fingerprint,
    )


def _matching_keys(track):
    second = int(track.ended_at.timestamp())
    return (track.uri, second), (track.title.casefold(), track.artist.casefold(), second)


def _overlap(user_id, tracks, *, from_api):
    times = [track.ended_at for track in tracks]
    return SpotifyListen.objects.filter(
        user_id=user_id, from_api=from_api,
        ended_at__range=(min(times) - timedelta(seconds=1), max(times) + timedelta(seconds=1)),
    ).exclude(fingerprint__startswith=STANDARD_PREFIX).only("uri", "title", "artist", "ended_at", "duration_ms")


def _merge_standard(user_id, tracks, previous_pk):
    """Keep the more precise source, pairing each listen at most once."""
    times = [track.ended_at for track in tracks]
    if not times:
        return 0
    rows = SpotifyListen.objects.filter(
        user_id=user_id,
        ended_at__gte=min(times).replace(second=0, microsecond=0),
        ended_at__lt=max(times).replace(second=0, microsecond=0) + timedelta(minutes=1),
    )
    standard = rows.filter(fingerprint__startswith=STANDARD_PREFIX)
    if not standard.exists():
        return 0

    def key(row):
        return row.ended_at.replace(second=0, microsecond=0), row.title.strip().casefold()

    candidates = defaultdict(list)
    fields = ("ended_at", "title", "artist", "ms_played", "from_api")
    for row in standard.only(*fields).order_by("-ms_played", "pk").iterator():
        candidates[key(row)].append(row)
    matched = []
    detailed = rows.exclude(fingerprint__startswith=STANDARD_PREFIX)
    for row in detailed.only(*fields).order_by("from_api", "pk").iterator():
        choices = candidates.get(key(row))
        if not choices:
            continue
        artist = row.artist.strip().casefold()
        for basic in choices:
            # A refresh can return the same API records many times. Never
            # consume another old play with an already processed record.
            if row.pk <= previous_pk and basic.pk <= previous_pk:
                continue
            name = basic.artist.strip().casefold()
            if artist != name and not (row.from_api and name and artist.startswith(name + ", ")):
                continue
            if not row.from_api and basic.ms_played != row.ms_played:
                continue
            matched.append(basic.pk)
            choices.remove(basic)
            break
    for start in range(0, len(matched), 500):
        standard.filter(pk__in=matched[start:start + 500]).delete()
    return len(matched)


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
    previous_pk = _last_pk(user_id)
    SpotifyListen.objects.bulk_create(
        [row for row in pending if known.isdisjoint(_matching_keys(row))], ignore_conflicts=True,
    )
    _merge_standard(user_id, pending, previous_pk)


def _last_pk(user_id):
    return SpotifyListen.objects.filter(user_id=user_id).aggregate(last=models.Max("pk"))["last"] or 0


def _replace_estimates(user_id, tracks):
    tracks = [row for row in tracks if not row.fingerprint.startswith(STANDARD_PREFIX)]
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
        previous_pk = _last_pk(user_id)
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
        merged = _merge_standard(user_id, tracks.values(), previous_pk) if added else 0
        added -= merged
        duplicates += merged
    coverage = f"{min(dates)} – {max(dates)} · " if dates else ""
    return f"{coverage}{added} added · {duplicates} duplicates · {excluded} non-music · {errors} errors"
