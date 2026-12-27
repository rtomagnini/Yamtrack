"""Listening statistics across Spotify refreshes and extended history."""

import calendar
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from heapq import nsmallest
from itertools import groupby

from dateutil.relativedelta import relativedelta
from django.core.cache import cache
from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import Coalesce, ExtractHour, NullIf, TruncDate, TruncMonth
from django.utils import timezone

from integrations.models import SpotifyListen

TRACK_TIME = Coalesce(NullIf("duration_ms", 0), "ms_played")
UNKNOWN_LENGTH = Q(duration_ms=None) | Q(duration_ms=0)


def duration(ms):
    minutes, seconds = divmod(ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:,} h {minutes:02} min"
    if minutes:
        return f"{minutes} min {seconds:02} s"
    return f"{seconds} s" if seconds or not ms else "<1 s"


def track_url(uri):
    if re.fullmatch(r"spotify:track:[A-Za-z0-9]+", uri):
        return "https://open.spotify.com/track/" + uri.split(":")[-1]
    return ""


def listens(user, start=None, end=None):
    rows = SpotifyListen.objects.filter(user=user).exclude(UNKNOWN_LENGTH, ms_played=0)
    if start:
        rows = rows.filter(ended_at__gte=start)
    if end:
        rows = rows.filter(ended_at__lt=end)
    return rows


def midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


@dataclass(slots=True)
class ListeningSession:
    start: datetime
    end: datetime
    ms: int = 0
    plays: int = 0
    tracks: list = field(default_factory=list)

    @property
    def time(self):
        return duration(self.ms)


def sessions(rows, *, detail=False):
    """Split on local playback dates and 30 minutes of actual idle time."""
    ordered = rows.order_by("ended_at", "pk")
    if detail:
        events = ((r.ended_at, r.ms_played, r.duration_ms, r) for r in ordered.iterator())
    else:
        values = ordered.values_list("ended_at", "ms_played", "duration_ms")
        events = ((end, played, length, None) for end, played, length in values.iterator())
    zone = timezone.get_current_timezone()
    current = None
    previous = None
    for end, played, length, track in events:
        local_end = end.astimezone(zone)
        # History reports actual playback, while API rows only have track length.
        start = end - timedelta(milliseconds=played or length or 0)
        if (current is None or local_end.date() != current.end.date()
                or start - previous >= timedelta(minutes=30)):
            if current:
                yield current
            local_start = start.astimezone(zone)
            if local_start.date() != local_end.date():
                local_start = midnight(local_end.date())
            current = ListeningSession(local_start, local_end)
        previous = end
        current.end = local_end
        current.ms += length or played
        current.plays += 1
        if detail:
            current.tracks.append(track)
    if current:
        yield current


def session_history(user):
    """Reuse the session index until a sync, import or duration update changes it."""
    rows = listens(user)
    state = rows.aggregate(last=Max("pk"), plays=Count("pk"), ms=Sum("duration_ms"))
    if not state["plays"]:
        return []
    zone = timezone.get_current_timezone_name()
    key = f"music:sessions:v1:{user.pk}:{zone}:{state['last']}:{state['plays']}:{state['ms']}"
    return cache.get_or_set(key, lambda: list(sessions(rows)), timeout=3600)


def period_sessions(user, start, end, history=None):
    if history is None:
        rows = listens(user, start)
        if end:
            rows = rows.filter(ended_at__lte=end)
        return list(sessions(rows))
    return [s for s in history if (not start or s.end >= start) and (not end or s.end <= end)]


def _rank(rows, fields, metric, annual=False):
    groups = rows.exclude(**{fields[0]: ""}).values(*fields).annotate(
        ms=Sum(TRACK_TIME), plays=Count("pk"),
    )
    if metric == "plays":
        groups = groups.filter(plays__gt=0)
    if not annual and fields[0] != "title":
        groups = groups.annotate(art_uri=Max("uri"))
    top = groups.order_by("-" + metric, *fields)[:5]
    return _entries(list(top), fields, metric, annual)


def _entries(top, fields, metric, annual):
    return [
        {
            "name": item[fields[0]],
            "artist": item["artist"] if len(fields) > 1 else "",
            "url": track_url(item.get("uri", "")),
            **({"art_uri": item.get("uri") or item.get("art_uri")} if not annual or "uri" in item else {}),
            "time": duration(item["ms"]),
            "plays": item["plays"],
            "width": round(100 * item[metric] / max(1, top[0][metric])),
        }
        for item in top
    ]


def _track_rankings(rows, result, annual):
    """Match unlabelled plays only when one Spotify URI fits the title and artist."""
    fields = ("title", "artist", "uri")
    if annual:
        rows = rows.annotate(month=TruncMonth("ended_at"))
    keys = ("month", *fields) if annual else fields
    grouped = list(rows.exclude(title="").values(*keys).annotate(
        ms=Sum(TRACK_TIME), plays=Count("pk"),
    ).order_by(*keys))
    identities = defaultdict(set)
    labels = {}
    for row in grouped:
        if row["uri"]:
            name = row["title"].strip().casefold()
            artist = row["artist"].strip().casefold()
            if artist:
                identities[name, artist].add(row["uri"])
                identities[name, artist.split(", ")[0]].add(row["uri"])
            labels.setdefault(row["uri"], row)

    def combine(records):
        totals = {}
        for row in records:
            name = row["title"].strip().casefold(), row["artist"].strip().casefold()
            matches = identities.get(name, ())
            uri = row["uri"] or (next(iter(matches)) if len(matches) == 1 else "")
            identity = uri or name
            if identity not in totals:
                totals[identity] = dict(labels.get(uri, row), ms=0, plays=0)
            totals[identity]["ms"] += row["ms"]
            totals[identity]["plays"] += row["plays"]
        return totals.values()

    def top(records, metric):
        winners = nsmallest(5, records, key=lambda r: (-r[metric], *(r[k] for k in fields)))
        return _entries(winners, fields, metric, annual)

    tracks = combine(grouped)
    result["tracks"] = len(tracks)
    for metric, categories in result["rankings"].items():
        categories["Tracks"] = top(tracks, metric)
    if annual:
        result["months"] = []
        for month, records in groupby(grouped, key=lambda row: row["month"]):
            monthly = combine(records)
            result["months"].append({
                "name": month.strftime("%B"), "ms": top(monthly, "ms"), "plays": top(monthly, "plays"),
            })


def comparable_periods(user, start, end):
    """Require activity in the first and last month of each comparison window."""
    for offset in (0, 1):
        first = start - relativedelta(years=offset)
        stop = end - relativedelta(years=offset)
        margin = min(timedelta(days=30), (stop - first) / 3)
        rows = listens(user, first, stop)
        if not rows.filter(ended_at__lt=first + margin).exists() or not rows.filter(
            ended_at__gte=stop - margin
        ).exists():
            return False
    return True


def _annual_details(user, rows, start, end, result):
    from integrations.spotify import track_covers

    entries = [row for groups in result["rankings"].values() for row in groups["Tracks"]]
    for month in result["months"]:
        entries.extend(month["ms"])
        entries.extend(month["plays"])
    # A different track on the same album may still have artwork in the cache.
    albums = [row for groups in result["rankings"].values() for row in groups["Albums"]]
    album_tracks = defaultdict(list)
    uris = {row["art_uri"] for row in entries if row["art_uri"]}
    candidates = rows.filter(album__in={row["name"] for row in albums}).exclude(uri="")
    for album, artist, uri in candidates.values_list("album", "artist", "uri").distinct().order_by("uri"):
        album_tracks[album, artist].append(uri)
        uris.add(uri)
    covers = track_covers(user, uris)
    for row in entries:
        row["cover"] = covers.get(row.pop("art_uri"), "")
    for row in albums:
        keys = album_tracks[row["name"], row["artist"]]
        row["cover"] = next((covers[key] for key in keys if key in covers), "")

    if not comparable_periods(user, start, end):
        return
    previous = listens(user, start - relativedelta(years=1), end - relativedelta(years=1))
    totals = previous.aggregate(ms=Sum(TRACK_TIME), plays=Count("pk"))
    if totals["plays"]:
        result["previous"] = {
            "year": start.year - 1,
            "time": duration(totals["ms"]),
            "plays": totals["plays"],
            "time_change": f"{(result['ms'] / totals['ms'] - 1) * 100:+.1f}%" if totals["ms"] else "",
            "play_change": f"{result['plays'] - totals['plays']:+,}",
        }


def _buckets(rows, expression):
    return rows.annotate(bucket=expression).values("bucket").annotate(
        ms=Sum(TRACK_TIME), plays=Count("pk"),
    ).order_by("bucket")


def _bars(values):
    peak = max(range(len(values)), key=lambda index: values[index][1], default=None)
    maximum = max(1, values[peak][1]) if peak is not None else 1
    ticks = {round(i * (len(values) - 1) / 4) for i in range(5)}
    return [
        {"label": label, "time": duration(ms), "peak": index == peak,
         "tick": index in ticks,
         "height": max(1 if ms else 0, round(100 * ms / maximum))}
        for index, (label, ms) in enumerate(values)
    ]


def summary(user, start, end, *, annual=False, listening_sessions=None):
    rows = listens(user, start, end)
    totals = rows.aggregate(ms=Sum(TRACK_TIME), plays=Count("pk"),
                            provisional=Count("pk", filter=UNKNOWN_LENGTH),
                            first=Min("ended_at"), last=Max("ended_at"))
    if totals["ms"] is None:
        return None
    if listening_sessions is None:
        listening_sessions = list(sessions(rows))
    count = len(listening_sessions)
    first = timezone.localdate(totals["first"])
    last = timezone.localdate(totals["last"])
    result = {
        "sessions": count,
        "average_session": duration(totals["ms"] // max(1, count)),
        "longest_session": duration(max((s.ms for s in listening_sessions), default=0)),
        "plays_per_session": round(totals["plays"] / max(1, count), 1),
        "time": duration(totals["ms"]), "minutes": totals["ms"] // 60000,
        "plays": totals["plays"], "provisional": totals["provisional"],
        "first": first.isoformat(), "last": last.isoformat(),
        "artists": rows.exclude(artist="").values("artist").distinct().count(),
        "albums": rows.exclude(album="").values("album", "artist").distinct().count(),
    }
    categories = {
        "Artists": ("artist",), "Albums": ("album", "artist"),
    }
    result["rankings"] = {
        metric: {"Tracks": [], **{name: _rank(rows, fields, metric, annual) for name, fields in categories.items()}}
        for metric in ("plays", "ms")
    }
    _track_rankings(rows, result, annual)
    if annual:
        result.update(_trend(rows, first, last, annual=True))
        result["ms"] = totals["ms"]
        _annual_details(user, rows, start, end, result)
    return result


def listening_trend(user, start, end, listening):
    """Use complete local days, with an exclusive upper bound."""
    if start and end:
        last = timezone.localdate(end - timedelta(microseconds=1))
        first = min(timezone.localdate(start), last - timedelta(days=29))
    elif listening:
        first = datetime.fromisoformat(listening["first"]).date()
        last = datetime.fromisoformat(listening["last"]).date()
        first = min(first, last - timedelta(days=29))
    else:
        return None
    rows = listens(user, midnight(first), end)
    return _trend(rows, first, last)


def _trend(rows, first, last, *, annual=False):
    result = {"start": first, "end": last} if not annual else {}
    hours = {row["bucket"]: row["ms"] for row in _buckets(rows, ExtractHour("ended_at"))}
    if not hours:
        return None
    # One local-day aggregate covers both the trend and weekday breakdown.
    daily = not annual and (last - first).days < 62
    days = defaultdict(int)
    buckets = defaultdict(int)
    for row in _buckets(rows, TruncDate("ended_at")):
        day = row["bucket"]
        days[day.isoweekday()] += row["ms"]
        buckets[day if daily else day.replace(day=1)] += row["ms"]
    result["hour"] = f"{max(hours, key=hours.get):02}:00"
    result["day"] = calendar.day_name[max(sorted(days), key=days.get) - 1]
    result["hours"] = _bars([(f"{i:02}:00", hours.get(i, 0)) for i in range(24)])
    result["days"] = _bars([(calendar.day_abbr[i], days.get(i + 1, 0)) for i in range(7)])
    cursor = first if daily else first.replace(day=1)
    values = []
    while cursor <= last:
        values.append((cursor.strftime("%d %b" if daily else "%b %Y"), buckets.get(cursor, 0)))
        cursor += timedelta(days=1 if daily else calendar.monthrange(cursor.year, cursor.month)[1])
    result["trend"] = _bars(values)
    result["group"] = "Daily" if daily else "Monthly"
    if annual:
        result["month"] = max(buckets, key=buckets.get).strftime("%B")
    return result


def timeline_days(rows):
    return _buckets(rows, TruncDate("ended_at")).annotate(
        provisional=Count("pk", filter=UNKNOWN_LENGTH),
    ).order_by("-bucket")
