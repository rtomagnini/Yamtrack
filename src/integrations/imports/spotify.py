"""Import extended Spotify history independently of the Web API."""

import hashlib
import json
from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.db import transaction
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
        for start in range(0, len(keys), 500):
            batch = keys[start:start + 500]
            existing = set(SpotifyListen.objects.filter(
                user_id=user_id, fingerprint__in=batch,
            ).values_list("fingerprint", flat=True))
            new = [tracks[key] for key in batch if key not in existing]
            SpotifyListen.objects.bulk_create(new, batch_size=500)
            added += len(new)
            duplicates += len(existing)
    coverage = f"{min(dates)} – {max(dates)} · " if dates else ""
    return f"{coverage}{added} added · {duplicates} duplicates · {excluded} non-music · {errors} errors"
