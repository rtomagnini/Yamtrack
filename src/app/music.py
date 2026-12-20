"""Listening statistics from user-supplied Spotify exports."""

import calendar
import re
from datetime import datetime, time, timedelta

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay, TruncDate, TruncMonth
from django.utils import timezone

from integrations.models import SpotifyListen

PLAY = Q(ms_played__gte=30000)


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


def _rank(rows, fields, metric):
    groups = rows.exclude(**{fields[0]: ""}).values(*fields).annotate(
        ms=Sum("ms_played"), plays=Count("pk", filter=PLAY),
    )
    if metric == "plays":
        groups = groups.filter(plays__gt=0)
    top = groups.order_by("-" + metric, *fields)[:5]
    return [
        {
            "name": item[fields[0]],
            "artist": item["artist"] if len(fields) > 1 else "",
            "url": track_url(item.get("uri", "")),
            "time": duration(item["ms"]),
            "plays": item["plays"],
            "width": round(100 * item[metric] / max(1, top[0][metric])),
        }
        for item in top
    ]


def _buckets(rows, expression):
    return rows.annotate(bucket=expression).values("bucket").annotate(
        ms=Sum("ms_played"), plays=Count("pk", filter=PLAY),
    ).order_by("bucket")


def _bars(values):
    peak = max((ms for _, ms in values), default=0)
    return [
        {"label": label, "time": duration(ms), "height": round(100 * ms / max(peak, 1))}
        for label, ms in values
    ]


def summary(user, start, end, *, annual=False):
    rows = listens(user, start, end)
    totals = rows.aggregate(ms=Sum("ms_played"), plays=Count("pk", filter=PLAY),
                            first=Min("ended_at"), last=Max("ended_at"))
    if totals["ms"] is None:
        return None
    first = timezone.localdate(totals["first"])
    last = timezone.localdate(totals["last"])
    result = {
        "time": duration(totals["ms"]), "plays": totals["plays"],
        "first": first.isoformat(), "last": last.isoformat(),
        "tracks": rows.values("title", "artist", "uri").distinct().count(),
        "artists": rows.exclude(artist="").values("artist").distinct().count(),
        "albums": rows.exclude(album="").values("album", "artist").distinct().count(),
    }
    categories = {
        "Tracks": ("title", "artist", "uri"), "Artists": ("artist",), "Albums": ("album", "artist"),
    }
    result["rankings"] = {
        metric: {name: _rank(rows, fields, metric) for name, fields in categories.items()}
        for metric in ("plays", "ms")
    }
    hours = {row["bucket"]: row["ms"] for row in _buckets(rows, ExtractHour("ended_at"))}
    days = {row["bucket"]: row["ms"] for row in _buckets(rows, ExtractIsoWeekDay("ended_at"))}
    result["hour"] = f"{max(hours, key=hours.get):02}:00"
    result["day"] = calendar.day_name[max(days, key=days.get) - 1]
    result["hours"] = _bars([(f"{i:02}:00", hours.get(i, 0)) for i in range(24)])
    result["days"] = _bars([(calendar.day_abbr[i], days.get(i + 1, 0)) for i in range(7)])
    daily = not annual and (last - first).days < 62
    expression = TruncDate("ended_at") if daily else TruncMonth("ended_at")
    buckets = {row["bucket"].date() if not daily else row["bucket"]: row["ms"]
               for row in _buckets(rows, expression)}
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
    return _buckets(rows, TruncDate("ended_at")).order_by("-bucket")
