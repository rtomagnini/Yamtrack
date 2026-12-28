"""Annual records and a compact timeline, frozen at generation time."""

from calendar import month_name
from collections import Counter, defaultdict
from datetime import date, time

from django.conf import settings
from django.utils import timezone

from app import music
from app.metadata import runtime_expression
from app.models import Episode, GameSession, Movie
from app.series_identity import series_report
from app.statistics import get_consumption_querysets
from app.wrapped_habits import streak_calendar
from app.wrapped_series import Screening, _runs


def previous_years(user, start):
    """Include unarchived years without loading full media objects."""
    days = defaultdict(Counter)
    screens = defaultdict(list)
    games = Counter()
    aliases = series_report(user).aliases
    for source, field in get_consumption_querysets(user):
        rows = source.filter(**{f"{field}__lt": start}).order_by()
        fields = [field]
        if source.model is Episode:
            rows = rows.filter(item__isnull=False).annotate(length=runtime_expression(user))
            fields += [
                "item__source", "related_season__related_tv_id",
                "related_season__related_tv__item_id", "related_season__item_id",
                "length", "related_season__item__season_number", "item__episode_number",
            ]
        elif source.model is GameSession:
            fields.append("minutes")
        for stamp, *values in rows.values_list(*fields).iterator():
            day = timezone.localdate(stamp)
            days[day.year][day] += 1
            if source.model is Movie:
                screens[day.year].append(Screening(stamp))
            elif source.model is GameSession:
                games[day.year] = max(games[day.year], values[0])
            elif source.model is Episode and values[0] != "youtube":
                _, tv, item, season, length, number, episode = values
                key = aliases[tv].item_id if tv in aliases else item or season
                screens[day.year].append(Screening(stamp, key, length, number, episode))
    for session in music.sessions(music.listens(user, end=start)):
        day = session.end.date()
        days[day.year][day] += 1
    for year, counts in days.items():
        stop = music.midnight(date(year + 1, 1, 1))
        marathon = max((len(run) for run in _runs(screens[year])), default=0)
        yield year, measures(counts, streak_calendar(counts, stop)["length"], marathon, games[year])


def measures(days, streak, marathon, game):
    months = Counter()
    for day, count in days.items():
        months[day.month] += count
    peak = min(months, key=lambda m: (-months[m], m))
    return {
        "covered": len(days) >= 3 and bool(months[1] and months[12]),
        "annual": sum(months.values()), "streak": streak, "marathon": marathon,
        "month": months[peak], "month_name": month_name[peak], "game": game,
    }


def personal_bests(year, current, previous):
    history = dict(previous)
    if not history:
        return None
    history[year] = current
    comparable = {y: row for y, row in history.items() if row["covered"]}
    rows = []
    for key, label, unit in (
        ("annual", "Most active year", "activities"),
        ("month", "Busiest month", "activities"),
        ("streak", "Longest streak", "days"),
        ("marathon", "Longest marathon", "episodes"),
        ("game", "Longest game session", ""),
    ):
        candidates = [y for y in comparable if comparable[y][key]]
        if len(candidates) < 2:
            continue
        winner = max(candidates, key=lambda y: (history[y][key], -y))
        best = history[winner][key]
        rows.append({
            "label": label, "year": winner, "new": winner == year,
            "month": history[winner]["month_name"] if key == "month" else "",
            "value": f"{best:,} {unit}" if unit else music.duration(best * 60000),
        })
    return {
        "rows": rows, "years": sorted(comparable),
        "partial": sorted(history.keys() - comparable.keys()),
        "new": sum(row["new"] for row in rows),
    }


def busiest_day(day, events):
    """Sample eight moments across the day, retaining all totals."""
    if len(events) < 2:
        return None
    events.sort(key=lambda e: (e[0].timestamp(), e[1], e[2]))
    formats = Counter(e[1] for e in events)
    total = sum(e[4] for e in events)
    stamps = Counter(int(e[0].timestamp()) for e in events)
    timeline = []
    for i in sorted({round(n * (len(events) - 1) / 7) for n in range(8)}):
        stamp, label, title, image, ms = events[i]
        local = timezone.localtime(stamp)
        timed = settings.TRACK_TIME and local.time() != time.min and stamps[int(stamp.timestamp())] == 1
        timeline.append({
            "clock": local.strftime("%H:%M") if timed else "",
            "category": label, "title": title, "image": image,
            "duration": music.duration(ms) if ms else "",
        })
    return {
        "date": f"{day:%A, %B} {day.day}", "count": len(events),
        "formats": dict(formats.most_common()), "timeline": timeline,
        "time": music.duration(total) if total else "",
    }
