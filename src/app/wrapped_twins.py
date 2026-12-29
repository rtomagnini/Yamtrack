"""Estimate simultaneous music and logged play/reading time for an annual snapshot."""

from bisect import bisect_left
from collections import Counter
from datetime import time

from django.conf import settings
from django.utils import timezone

from app.metadata import display_metadata
from app.models import BookSession, ComicSession, GameSession, Item, MangaSession

MIN_OVERLAP_MS = 60_000
MIN_PICK_MS = 30_000


def _activity_windows(user, start, end):
    # Manual progress is timestamped on submission. Imported totals and history
    # migrations do not reliably describe individual sessions.
    floor = int(start.timestamp() * 1000)
    for model, relation in (
        (GameSession, "game"), (BookSession, "book"),
        (ComicSession, "comic"), (MangaSession, "manga"),
    ):
        rows = model.objects.filter(
            **{f"{relation}__user": user}, session_date__gte=start, session_date__lt=end, minutes__gt=0,
        )
        if model is not MangaSession:
            rows = rows.filter(source=model.SessionSource.MANUAL)
        for date, minutes, item in rows.order_by().values_list(
            "session_date", "minutes", f"{relation}__item_id",
        ).iterator():
            if timezone.localtime(date).time() == time.min:
                continue  # As in the day timeline, midnight can mean a date-only entry.
            stop = int(date.timestamp() * 1000)
            begin = max(floor, stop - minutes * 60_000)
            if begin < stop:
                yield begin, stop, item if model is GameSession else None


def _overlap(windows, listens):
    """Sweep half-open intervals in absolute time, counting each millisecond only once."""
    events = []
    starts, ends = [], []
    for begin, stop, game in sorted(windows, key=lambda row: row[0]):
        events.extend(((begin, "activity", game, 1), (stop, "activity", game, -1)))
        if ends and begin <= ends[-1]:
            ends[-1] = max(ends[-1], stop)
        else:
            starts.append(begin)
            ends.append(stop)
    if not events:
        return None
    # Ignore gaps even within a Spotify session. Keep only plays that intersect
    # at least one activity, so long listening histories need little extra memory.
    for pk, date, played, length, api, artist, title, uri in listens:
        stop = int(date.timestamp() * 1000)
        begin = stop - (played or (length if api else 0) or 0)
        index = bisect_left(starts, stop) - 1
        if begin >= stop or index < 0 or ends[index] <= begin:
            continue
        track = (api, -begin, pk, artist.strip(), title.strip(), uri)
        events.extend(((begin, "track", track, 1), (stop, "track", track, -1)))

    active, playing = Counter(), set()
    games, artists, tracks = Counter(), Counter(), Counter()
    info = {}
    eligible = overlap = gaming = reading = 0
    last = 0
    for stamp, kind, key, change in sorted(events, key=lambda event: event[0]):
        elapsed = stamp - last
        last = stamp
        if elapsed and active:
            eligible += elapsed
            if playing:
                overlap += elapsed
                # Prefer actual listening history over inferred API durations.
                _, _, _, artist, title, uri = min(playing)
                active_games = active.keys() - {None}
                if active_games:
                    gaming += elapsed
                    for game in active_games:
                        games[game] += elapsed
                    if artist:
                        artist_key = artist.casefold()
                        artists[artist_key] += elapsed
                        info.setdefault(artist_key, (artist, uri))
                if None in active:
                    reading += elapsed
                    if title:
                        song = (title.casefold(), artist.casefold())
                        tracks[song] += elapsed
                        info.setdefault(song, (title, artist, uri))
        if kind == "activity":
            active[key] += change
            if not active[key]:
                del active[key]
        elif change > 0:
            playing.add(key)
        else:
            playing.remove(key)
    if overlap < MIN_OVERLAP_MS:
        return None
    return eligible, overlap, gaming, reading, games, artists, tracks, info


def media_twins(user, rows, start, end):
    """Store only the summary and winning picks, never timestamps or raw logs."""
    from app.music import duration
    from integrations.spotify import ranking_covers, recent_snapshot

    if not settings.TRACK_TIME:
        return None

    plays = rows.order_by("ended_at", "pk").values_list(
        "pk", "ended_at", "ms_played", "duration_ms", "from_api", "artist", "title", "uri",
    ).iterator()
    result = _overlap(_activity_windows(user, start, end), plays)
    if not result:
        return None
    eligible, overlap, gaming, reading, games, artists, tracks, info = result
    picks = []
    if games:
        game, ms = games.most_common(1)[0]
        if ms >= MIN_PICK_MS:
            item = display_metadata(Item.objects.get(pk=game), user)
            picks.append({"kind": "game", "label": "Most time with music", "title": item.title,
                          "image": item.image, "time": duration(ms)})
    portraits, covers = [], []
    if artists:
        key, ms = artists.most_common(1)[0]
        if ms >= MIN_PICK_MS:
            name, uri = info[key]
            portraits.append({"name": name, "art_uri": uri, "kind": "artist",
                              "label": "Top artist across all games", "time": duration(ms)})
    for rank, (key, ms) in enumerate(tracks.most_common(3), 1):
        if ms >= MIN_PICK_MS:
            name, artist, uri = info[key]
            covers.append({"name": name, "artist": artist, "art_uri": uri,
                           "kind": "track", "label": f"Reading track #{rank}", "time": duration(ms)})
    if portraits or covers:
        ranking_covers(user, {"twins": {"Artists": portraits, "Tracks": covers}}, recent_snapshot(user))
        for pick in portraits + covers:
            pick["title"] = pick.pop("name")
            pick["image"] = pick.pop("cover", None) or ""
            picks.append(pick)
    return {
        "time": duration(overlap), "eligible": duration(eligible),
        "share": round(100 * overlap / eligible, 1),
        "gaming": duration(gaming) if gaming else "", "reading": duration(reading) if reading else "",
        "picks": picks,
    }
