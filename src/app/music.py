"""Listening statistics across Spotify refreshes and extended history."""

import calendar
import re
from collections import defaultdict
from datetime import datetime, time, timedelta
from heapq import nsmallest
from itertools import groupby

from dateutil.relativedelta import relativedelta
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
    rows = SpotifyListen.objects.filter(user=user)
    if start:
        rows = rows.filter(ended_at__gte=start)
    if end:
        rows = rows.filter(ended_at__lt=end)
    return rows


def midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def _rank(rows, fields, metric, annual=False):
    groups = rows.exclude(**{fields[0]: ""}).values(*fields).annotate(
        ms=Sum(TRACK_TIME), plays=Count("pk"),
    )
    if metric == "plays":
        groups = groups.filter(plays__gt=0)
    top = groups.order_by("-" + metric, *fields)[:5]
    return _entries(list(top), fields, metric, annual)


def _entries(top, fields, metric, annual):
    return [
        {
            "name": item[fields[0]],
            "artist": item["artist"] if len(fields) > 1 else "",
            "url": track_url(item.get("uri", "")),
            **({"art_uri": item["uri"]} if annual and "uri" in item else {}),
            "time": duration(item["ms"]),
            "plays": item["plays"],
            "width": round(100 * item[metric] / max(1, top[0][metric])),
        }
        for item in top
    ]


def _annual_details(user, rows, start, end, result):
    from integrations.spotify import track_covers

    fields = ("title", "artist", "uri")
    grouped = (
        rows.exclude(title="").annotate(month=TruncMonth("ended_at"))
        .values("month", *fields).annotate(ms=Sum(TRACK_TIME), plays=Count("pk"))
        .order_by("month", *fields)
    )
    # One grouped query for both monthly rankings, keeping only the winners.
    months = []
    entries = [row for groups in result["rankings"].values() for row in groups["Tracks"]]
    for month, rows_in_month in groupby(grouped.iterator(), key=lambda row: row["month"]):
        tracks = list(rows_in_month)
        winners = {"name": month.strftime("%B")}
        for metric in ("ms", "plays"):
            top = nsmallest(5, tracks, key=lambda row: -row[metric])
            winners[metric] = _entries(top, fields, metric, True)
            entries.extend(winners[metric])
        months.append(winners)
    result["months"] = months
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


def summary(user, start, end, *, annual=False):
    rows = listens(user, start, end)
    totals = rows.aggregate(ms=Sum(TRACK_TIME), plays=Count("pk"),
                            provisional=Count("pk", filter=UNKNOWN_LENGTH),
                            first=Min("ended_at"), last=Max("ended_at"))
    if totals["ms"] is None:
        return None
    first = timezone.localdate(totals["first"])
    last = timezone.localdate(totals["last"])
    result = {
        "time": duration(totals["ms"]), "minutes": totals["ms"] // 60000,
        "plays": totals["plays"], "provisional": totals["provisional"],
        "first": first.isoformat(), "last": last.isoformat(),
        "tracks": rows.values("title", "artist", "uri").distinct().count(),
        "artists": rows.exclude(artist="").values("artist").distinct().count(),
        "albums": rows.exclude(album="").values("album", "artist").distinct().count(),
    }
    categories = {
        "Tracks": ("title", "artist", "uri"), "Artists": ("artist",), "Albums": ("album", "artist"),
    }
    result["rankings"] = {
        metric: {name: _rank(rows, fields, metric, annual) for name, fields in categories.items()}
        for metric in ("plays", "ms")
    }
    hours = {row["bucket"]: row["ms"] for row in _buckets(rows, ExtractHour("ended_at"))}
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
        result["ms"] = totals["ms"]
        _annual_details(user, rows, start, end, result)
        result["month"] = max(buckets, key=buckets.get).strftime("%B")
    return result


def timeline_days(rows):
    return _buckets(rows, TruncDate("ended_at")).annotate(
        provisional=Count("pk", filter=UNKNOWN_LENGTH),
    ).order_by("-bucket")
