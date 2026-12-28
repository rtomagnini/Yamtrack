"""Series stories derived from the annual activity stream, without provider calls."""

from calendar import month_abbr
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby
from operator import attrgetter

from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app.metadata import display_metadata
from app.statistics import calculate_streaks

MIN_EPISODES = 3
MAX_BREAK = timedelta(minutes=45)


@dataclass(frozen=True, slots=True)
class Screening:
    """A dated episode or movie, stored without its related Django objects."""

    end: datetime
    series: int | None = None  # Movies interrupt a run.
    minutes: int | None = None
    season: int | None = None
    number: int | None = None

    @property
    def code(self):
        """Return the episode label when both numbers are known."""
        if self.season is None or self.number is None:
            return ""
        return f"S{self.season:02}E{self.number:02}"


def _runs(screenings):
    """Partition by elapsed time, using UTC even across daylight saving changes."""
    run = []
    seen = set()
    screenings.sort(key=attrgetter("end"))
    for _, simultaneous in groupby(screenings, key=attrgetter("end")):
        batch = list(simultaneous)
        entry = batch[0]
        usable = len(batch) == 1 and entry.series is not None and entry.minutes
        if run:
            gap = entry.end - run[-1].end - timedelta(minutes=entry.minutes or 0)
            if (
                not usable
                or entry.series != run[-1].series
                or not timedelta() <= gap <= MAX_BREAK
                or (entry.code and entry.code in seen)
            ):
                if len(run) >= MIN_EPISODES:
                    yield run
                run = []
                seen.clear()
        if usable:
            run.append(entry)
            seen.add(entry.code)
    if len(run) >= MIN_EPISODES:
        yield run


def _artwork(item, user):
    item = display_metadata(item, user)
    return {
        "title": item.title,
        "image": item.image,
        "background": getattr(item, "backdrop_url", None) or item.image,
    }


def _marathons(screenings, titles, user, *, include_duration=False):
    sessions = []
    for run in _runs(screenings):
        first, last = run[0], run[-1]
        start = timezone.localtime(first.end - timedelta(minutes=first.minutes))
        minutes = sum(entry.minutes for entry in run)
        sessions.append(
            {
                "series": first.series,
                "count": len(run),
                "minutes": minutes,
                "time": minutes_to_hhmm(minutes),
                "date": start.strftime("%b %d").replace(" 0", " "),
                "first": first.code,
                "last": last.code,
            },
        )
    sessions.sort(key=lambda row: (-row["count"], -row["minutes"]))
    ranked = [
        {**row, **_artwork(titles[row["series"]].item, user)} for row in sessions[:5]
    ]
    if not include_duration:
        return ranked
    longest = max(sessions, key=lambda row: row["minutes"], default=None)
    if longest:
        longest = {**longest, **_artwork(titles[longest["series"]].item, user)}
    return ranked, longest


def _companion(screenings, titles, user):
    days = defaultdict(Counter)
    for entry in screenings:
        if entry.series is not None:
            days[entry.series][timezone.localdate(entry.end)] += 1
    records = {}
    for key, dates in days.items():
        months = Counter(day.month for day in dates)
        records[key] = {
            "days": len(dates),
            "streak": calculate_streaks(dates, max(dates))[1],
            "months": len(months),
            "calendar": [
                {"label": month_abbr[m], "days": months[m]} for m in range(1, 13)
            ],
        }
    if not records:
        return None

    def leader(metric):
        return max(
            records,
            key=lambda key: (
                records[key][metric],
                records[key]["days"],
                titles[key].count,
                -key,
            ),
        )

    winner = leader("days")
    if records[winner]["days"] == 1:
        return None
    result = {**records[winner], **_artwork(titles[winner].item, user), "other": []}
    for metric, label in (("streak", "days in a row"), ("months", "active months")):
        key = leader(metric)
        if key != winner:
            result["other"].append(
                {
                    "title": display_metadata(titles[key].item, user).title,
                    "value": records[key][metric],
                    "label": label,
                },
            )
    return result


def series_stories(user, titles, screenings, by_time):
    """Compile the optional series chapters for the annual snapshot."""
    if not titles:
        return {}
    total = sum(title.minutes for title in titles.values())
    days = defaultdict(set)
    for entry in screenings:
        if entry.series is not None:
            days[entry.series].add(timezone.localdate(entry.end))
    episodes = sum(title.count for title in titles.values())
    active = sum(map(len, days.values()))

    def score(key):
        title = titles[key]
        return (title.minutes / (total or 1) + title.count / episodes + len(days[key]) / active,
                title.minutes, title.count, -key)

    winner = max(titles, key=score)
    title = titles[winner]
    runs, longest = _marathons(screenings, titles, user, include_duration=True)
    return {
        "winner": {**_artwork(title.item, user), "count": title.count, "days": len(days[winner]),
                   "time": minutes_to_hhmm(title.minutes) if title.minutes else "", "timed": bool(total)},
        "by_time": by_time,
        "share": round(100 * max(title.minutes for title in titles.values()) / total)
        if total
        else 0,
        "marathons": runs,
        "longest": longest,
        "companion": _companion(screenings, titles, user),
    }
