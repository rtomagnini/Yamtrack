"""Quarterly leaders for a frozen Wrapped edition."""

from collections import Counter, defaultdict

from app import music
from app.metadata import display_metadata

LABELS = {
    "tv": "TV",
    "youtube": "YouTube",
    "music": "Music",
    "movie": "Movie",
    "game": "Gaming",
    "book": "Reading",
}
PERIODS = ("Jan – Mar", "Apr – Jun", "Jul – Sep", "Oct – Dec")  # noqa: RUF001


class QuarterlyActivity:
    """Rank the same formats and activities as the monthly Wrapped chart."""

    def __init__(self):
        """Keep title totals without retaining individual events."""
        self.titles = {}
        self.minutes = defaultdict(Counter)
        self.counts = defaultdict(Counter)

    def add(self, day, kind, item, minutes):
        """Use a series or channel as the parent of all its episodes."""
        key = (day.month - 1) // 3, kind
        self.titles.setdefault(item.pk, item)
        self.minutes[key][item.pk] += minutes or 0
        self.counts[key][item.pk] += 1

    def _leaders(self, user, quarter, kind, artists):
        if kind == "music":
            return [
                {"title": row["name"], "image": row.get("cover") or ""}
                for row in artists[quarter]
            ]
        minutes = self.minutes[quarter, kind]
        counts = self.counts[quarter, kind]
        keys = sorted(counts, key=lambda pk: (-minutes[pk], -counts[pk], pk))
        leaders = []
        for pk in keys[:3]:
            item = display_metadata(self.titles[pk], user)
            leaders.append({"title": item.title, "image": item.image})
        return leaders

    def summary(self, user, months, listening):
        """Compare exact Spotify milliseconds with recorded or estimated time."""
        listening = listening or {}
        music_ms = listening.get("monthly_ms", [0] * 12)
        artists = listening.get("quarter_artists", [[], [], [], []])
        result = []
        for quarter, period in enumerate(PERIODS):
            start = quarter * 3
            times = Counter()
            counts = Counter()
            for month in months[start : start + 3]:
                counts.update(month["activities"])
                for key, minutes in month["minutes"].items():
                    times[key] += minutes * 60000
            times["music"] = sum(music_ms[start : start + 3])
            if not counts.total():
                continue
            kind = min(counts, key=lambda k: (-times[k], -counts[k], k))
            timed = bool(times.total())
            total = times if timed else counts
            amount = total[kind]
            value = (
                music.duration(amount)
                if timed
                else (f"{amount:,} {'activity' if amount == 1 else 'activities'}")
            )
            result.append(
                {
                    "quarter": quarter + 1,
                    "period": period,
                    "kind": kind,
                    "label": LABELS[kind],
                    "value": value,
                    "share": round(100 * amount / total.total()),
                    "timed": timed,
                    "leaders": self._leaders(user, quarter, kind, artists),
                },
            )
        return result
