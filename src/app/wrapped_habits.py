"""Wrapped habits based on activity timestamps, independently of runtimes."""

from calendar import day_abbr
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
    weekdays = [0] * 7
    dates = set()
    for stamp, count in timestamps.items():
        if count != 1:
            continue
        local = timezone.localtime(stamp)
        if local.time() == time.min:
            continue
        hours[local.hour] += 1
        weekdays[local.weekday()] += 1
        dates.add(local.date())
    if sum(hours) < MIN_LOGS or len(dates) < MIN_DAYS:
        return None
    name, reason = _profile(hours, weekdays, streak, marathons)
    peak = max(hours)
    busiest = max(weekdays)
    return {
        "name": name,
        "reason": reason,
        "sample": sum(hours),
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
