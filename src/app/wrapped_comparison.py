"""Compare equivalent local calendar periods when building a Wrapped snapshot."""

from calendar import month_name
from collections import Counter, defaultdict
from datetime import time, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate

from app.helpers import minutes_to_hhmm
from app import music
from app.metadata import display_metadata, runtime_expression
from app.models import (
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    Item,
    MangaSession,
    Movie,
)
from app.series_identity import series_report
from app.statistics import get_consumption_querysets
from app.wrapped_evolution import compare_leaders

MIN_ACTIVE_DAYS = 3
FORMATS = {"tv": "TV shows", "movie": "Movies", "youtube": "YouTube",
           "game": "Games", "book": "Reading", "music": "Music"}


def time_kind(model, youtube=False):
    if youtube:
        return "youtube"
    return {Episode: "tv", Movie: "movie", GameSession: "game"}.get(model, "book")


def time_highlights(daily, end):
    """Find peak accumulated time and the largest shift in adjacent monthly mixes."""
    monthly = defaultdict(Counter)
    days = Counter()
    for day, formats in daily.items():
        if formats.total():
            monthly[day.month].update(formats)
            days[day.month] += 1
    if not monthly:
        return None
    peak = min(daily, key=lambda day: (-daily[day].total(), day))
    result = {"day": peak.strftime("%b %d"), "time": music.duration(daily[peak].total()),
              "format": FORMATS[daily[peak].most_common(1)[0][0]]}
    largest = 0
    for month in range(2, 13):
        if min(days[month - 1], days[month]) < MIN_ACTIVE_DAYS:
            continue
        if month == end.month and end.year == peak.year:
            continue
        old, new = monthly[month - 1], monthly[month]
        changes = {key: new[key] / new.total() - old[key] / old.total() for key in FORMATS}
        # Half the L1 distance equals the total share that moved between formats.
        shift = round(50 * sum(map(abs, changes.values())), 1)
        if shift > largest:
            largest = shift
            key = max(changes, key=changes.get)
            result["shift"] = {
                "before": month_name[month - 1], "after": month_name[month], "points": shift,
                "format": FORMATS[key], "from": round(100 * old[key] / old.total(), 1),
                "to": round(100 * new[key] / new.total(), 1),
            }
    return result


def _time_change(previous, daily, compare_music):
    current = Counter()
    for formats in daily.values():
        current.update(formats)
    excluded = not compare_music and bool(previous["music"] or current["music"])
    if excluded:
        previous.pop("music", None)
        current.pop("music", None)
    before, now = previous.total(), current.total()
    if not before or not now:
        return None
    result = _row("Combined time", before, now)
    result.update(before=music.duration(before), now=music.duration(now), excluded_music=excluded)
    gains = current - previous
    if gains:
        kind, ms = gains.most_common(1)[0]
        result.update(growth=FORMATS[kind], gain=music.duration(ms))
    return result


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


def _previous_period(user, end, rankings=None):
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
    durations = Counter()
    dates = set()
    for session in music.sessions(music.listens(user, start, stop)):
        dates.add(session.end.date())
        totals["music"] += 1
        durations["music"] += session.ms
    for source, field in get_consumption_querysets(user):
        model = source.model
        rows = source.filter(**{f"{field}__gte": start, f"{field}__lt": stop})
        group = ()
        if model is Episode:
            rows = rows.filter(item__isnull=False)
            group = ("item__source",)
            if rankings is not None:
                rows = rows.annotate(show_key=series_report(user).title("item_id"))
                group += ("show_key", "related_season__item_id")
        measure = Count("pk")
        if model is GameSession:
            measure = Sum("minutes")
            if rankings is not None:
                group = ("game__item_id",)
        elif model is ComicSession:
            measure = Sum("issues_read")
        daily = rows.order_by().values(*group, day=TruncDate(field))
        runtime = runtime_expression(user) if model in (Movie, Episode) else "minutes"
        for row in daily.annotate(total=measure, elapsed=Sum(runtime)):
            dates.add(row["day"])
            key = "youtube" if row.get("item__source") == "youtube" else model
            totals[key] += row["total"] or 0
            if rankings is not None:
                if model is Episode:
                    category = "channel" if key == "youtube" else "series"
                    rankings[category][row["show_key"] or row["related_season__item_id"]] += row["total"]
                elif model is GameSession:
                    rankings["game"][row["game__item_id"]] += row["total"] or 0
            durations[time_kind(model, key == "youtube")] += (row["elapsed"] or 0) * 60000
    return totals, len(dates), durations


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


def _leader_changes(user, previous, current):
    # Resolve only the winners, never the full historical catalog.
    picks = {}

    def describe(pk):
        if pk not in picks:
            item = display_metadata(Item.objects.get(pk=pk), user)
            picks[pk] = {"title": item.title, "image": item.image}
        return picks[pk]

    rows = []
    for key, kind, label, display in (
        ("series", "tv", "TV shows", lambda n: f"{n:,} episode" + ("s" if n != 1 else "")),
        ("channel", "youtube", "YouTube", lambda n: f"{n:,} video" + ("s" if n != 1 else "")),
        ("game", "game", "Games", minutes_to_hhmm),
    ):
        row = compare_leaders(kind, label, previous[key], current[key], describe, display)
        if row:
            rows.append(row)
    return rows


def annual_comparison(user, end, current, active_days, daily=None, *, rankings=None):
    """Reuse current totals and fetch only grouped numbers for the previous year."""
    if active_days < MIN_ACTIVE_DAYS:
        return None
    prior = defaultdict(Counter) if rankings is not None else None
    previous, previous_days, durations = _previous_period(user, end, prior)
    if previous_days < MIN_ACTIVE_DAYS:
        return None
    rows = []
    through = end - timedelta(days=1) if end.time() == time.min else end
    compare_music = music.comparable_periods(user, music.midnight(through.date().replace(month=1, day=1)), end)
    for key, label in METRICS.items():
        before, now = previous[key], current.get(key, 0)
        if key == "music" and not compare_music:
            continue
        if before or now:
            rows.append(_row(label, before, now, duration=key is GameSession))
    if not rows:
        return None
    return {
        "previous_year": through.year - 1,
        "evolution": _leader_changes(user, prior, rankings) if rankings is not None else [],
        "time": _time_change(durations, daily, compare_music) if daily else None,
        "previous_days": previous_days,
        "through": through.strftime(
            "%b %d" if end.time() == time.min else "%b %d, %H:%M",
        ),
        "rows": rows,
    }
