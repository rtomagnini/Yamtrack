"""Wrapped habits based on activity timestamps, independently of runtimes."""

from calendar import day_abbr, month_abbr
from collections import Counter
from datetime import time, timedelta

from django.conf import settings
from django.utils import timezone

MIN_LOGS = 10
MIN_DAYS = 3
MIN_FORMATS = 3
MIN_MARATHONS = 3
DAILY_STREAK = 14


def _profile(hours, weekdays, streak, marathons):
    """Prefer recurring patterns, then a majority time slot or a mixed profile."""
    if streak >= DAILY_STREAK:
        return "Daily Ritual", f"You logged activity on {streak} consecutive days."
    if marathons >= MIN_MARATHONS:
        return "Binge Watcher", "You had at least three series marathons this year."
    total = sum(hours)
    patterns = (
        ("Weekend Warrior", sum(weekdays[5:]), "on Saturdays and Sundays"),
        ("Night Owl", sum(hours[21:] + hours[:5]), "between 9 pm and 5 am"),
        ("Early Bird", sum(hours[5:12]), "between 5 am and noon"),
        ("Afternoon Regular", sum(hours[12:18]), "between noon and 6 pm"),
        ("Evening Regular", sum(hours[18:21]), "between 6 pm and 9 pm"),
    )
    for name, count, window in patterns:
        if count * 2 > total:
            share = round(100 * count / total)
            return name, f"{share}% of your timed activities fell {window}."
    return "Mix It Up", "No single part of the day took more than half your activity."


def build_habits(timestamps, streak, marathons):
    """Ignore probable date-only records and batches with identical timestamps."""
    if not settings.TRACK_TIME:
        return None
    hours = [0] * 24
    periods = [[0] * 4 for _ in range(2)]
    weekdays = [0] * 7
    dates = set()
    for stamp, count in timestamps.items():
        if count != 1:
            continue
        local = timezone.localtime(stamp)
        if local.time() == time.min:
            continue
        hours[local.hour] += 1
        periods[int(local.weekday() >= 5)][local.hour // 6] += 1
        weekdays[local.weekday()] += 1
        dates.add(local.date())
    if sum(hours) < MIN_LOGS or len(dates) < MIN_DAYS:
        return None
    name, reason = _profile(hours, weekdays, streak, marathons)
    peak = max(hours)
    busiest = max(weekdays)
    split = []
    for label, counts in zip(("Weekdays", "Weekends"), periods, strict=True):
        total = sum(counts)
        active = sum((day.weekday() >= 5) == (label == "Weekends") for day in dates)
        if active:
            split.append({
                "label": label, "total": total, "average": round(total / active, 1),
                "parts": [{"label": part, "count": n, "share": round(100 * n / total, 1)}
                          for part, n in zip(("Overnight", "Morning", "Afternoon", "Evening"), counts, strict=True)],
            })
    return {
        "name": name,
        "reason": reason,
        "sample": sum(hours),
        "split": split if len(split) == 2 else [],
        "peak_hour": f"{hours.index(peak):02d}:00",
        "peak_count": peak,
        "hours": [
            {
                "label": f"{hour:02d}:00",
                "count": count,
                "level": round(100 * count / peak),
                "angle": hour * 15,
            }
            for hour, count in enumerate(hours)
        ],
        "weekdays": [
            {
                "label": day_abbr[index],
                "count": count,
                "level": round(100 * count / busiest),
            }
            for index, count in enumerate(weekdays)
        ],
    }


def streak_calendar(days, end):
    """Map local activity through the exclusive cutoff. Earliest run wins ties."""
    if not days:
        return None
    last = (end - timedelta(microseconds=1)).date()
    first = last.replace(month=1, day=1)
    length = (last - first).days + 1
    run = best = 0
    start = first
    for offset in range(length):
        day = first + timedelta(days=offset)
        run = run + 1 if days.get(day, 0) else 0
        if run > best:
            best = run
            start = day - timedelta(days=run - 1)
    if not best:
        return None

    finish = start + timedelta(days=best - 1)
    months = []
    for offset in range(length):
        day = first + timedelta(days=offset)
        if day.day == 1:
            months.append({"name": month_abbr[day.month], "offset": day.weekday() + 1, "days": ""})
        # A compact string keeps the snapshot small, one character per date.
        state = "s" if start <= day <= finish else "a" if days.get(day, 0) else "i"
        months[-1]["days"] += state
    return {
        "months": months, "length": best, "total": length,
        "perfect": best == length and length > 1,
        "start": f"{start:%b} {start.day}", "end": f"{finish:%b} {finish.day}",
    }


def activity_records(days, daily_formats):
    """Find the busiest calendar week and the day with the most different formats."""
    weeks = Counter()
    for day, count in days.items():
        weeks[day - timedelta(days=day.weekday())] += count
    records = []
    if len(weeks) > 1:
        monday = min(weeks, key=lambda day: (-weeks[day], day))
        sunday = monday + timedelta(days=6)
        if weeks[monday] > max(days.values()):
            records.append(
                {
                    "label": "Busiest week",
                    "date": f"{monday:%b %d} to {sunday:%b %d}".replace(" 0", " "),
                    "value": f"{weeks[monday]:,} activities",
                },
            )
    if daily_formats:
        day = min(daily_formats, key=lambda d: (-len(daily_formats[d]), d))
        if len(daily_formats[day]) >= MIN_FORMATS:
            records.append(
                {
                    "label": "Most variety",
                    "date": day.strftime("%B %d").replace(" 0", " "),
                    "value": f"{len(daily_formats[day])} formats",
                },
            )
    return records
