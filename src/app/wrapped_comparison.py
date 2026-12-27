"""Compare equivalent local calendar periods when building a Wrapped snapshot."""

from collections import Counter
from datetime import time, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate

from app.helpers import minutes_to_hhmm
from app import music
from app.models import (
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    MangaSession,
    Movie,
)
from app.statistics import get_consumption_querysets

MIN_ACTIVE_DAYS = 3
METRICS = {
    Movie: "Movies",
    Episode: "TV episodes",
    "youtube": "YouTube videos",
    GameSession: "Gaming time",
    BookSession: "Book sessions",
    ComicSession: "Comic issues",
    MangaSession: "Manga chapters",
    "music": "Music sessions",
}


def _previous_period(user, end):
    through = end - timedelta(microseconds=1)
    start = end.replace(
        year=through.year - 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0,
    )
    try:
        stop = end.replace(year=end.year - 1)
    except ValueError:
        # A preview on February 29 has no equivalent day in the prior year.
        stop = start.replace(month=3)
    totals = Counter()
    dates = set()
    for session in music.sessions(music.listens(user, start, stop)):
        dates.add(session.end.date())
        totals["music"] += 1
    for source, field in get_consumption_querysets(user):
        model = source.model
        rows = source.filter(**{f"{field}__gte": start, f"{field}__lt": stop})
        group = ()
        if model is Episode:
            rows = rows.filter(item__isnull=False)
            group = ("item__source",)
        measure = Count("pk")
        if model is GameSession:
            measure = Sum("minutes")
        elif model is ComicSession:
            measure = Sum("issues_read")
        daily = rows.order_by().values(*group, day=TruncDate(field))
        for row in daily.annotate(total=measure):
            dates.add(row["day"])
            key = "youtube" if row.get("item__source") == "youtube" else model
            totals[key] += row["total"] or 0
    return totals, len(dates)


def _row(label, before, now, *, duration=False):
    def display(value):
        return minutes_to_hhmm(value) if duration else f"{value:,}"

    maximum = max(before, now)
    if not before:
        change = "New"
    elif before == now:
        change = "0%"
    else:
        percent = (now - before) * 100 / before
        change = (
            f"{percent:+.0f}%"
            if abs(percent) >= 1
            else ("↑ <1%" if now > before else "↓ <1%")
        )
    return {
        "label": label,
        "before": display(before),
        "now": display(now),
        "previous_width": round(100 * before / maximum),
        "current_width": round(100 * now / maximum),
        "change": change,
        "direction": "up" if now > before else "down" if now < before else "same",
    }


def annual_comparison(user, end, current, active_days):
    """Reuse current totals and fetch only grouped numbers for the previous year."""
    if active_days < MIN_ACTIVE_DAYS:
        return None
    previous, previous_days = _previous_period(user, end)
    if previous_days < MIN_ACTIVE_DAYS:
        return None
    rows = []
    through = end - timedelta(days=1) if end.time() == time.min else end
    for key, label in METRICS.items():
        before, now = previous[key], current.get(key, 0)
        if key == "music" and not music.comparable_periods(user, music.midnight(through.date().replace(month=1, day=1)), end):
            continue
        if before or now:
            rows.append(_row(label, before, now, duration=key is GameSession))
    if not rows:
        return None
    return {
        "previous_year": through.year - 1,
        "previous_days": previous_days,
        "through": through.strftime(
            "%b %d" if end.time() == time.min else "%b %d, %H:%M",
        ),
        "rows": rows,
    }
