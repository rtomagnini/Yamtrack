"""Find concentrated periods of activity using local dates from one Wrapped year."""

from collections import Counter, defaultdict

from app.helpers import minutes_to_hhmm

WEEK = 7
MIN_REPEATS = 2


def _label(day):
    return f"{day:%b} {day.day}"


class Peaks:
    """Group each title by active day, never by fixed calendar week."""

    def __init__(self):
        """Keep daily weights and event counts separate for game sessions."""
        self.totals = defaultdict(Counter)
        self.counts = defaultdict(Counter)

    def add(self, key, day, value=1):
        """Record one play, watch or timed session."""
        if value:
            self.totals[key][day] += value
            self.counts[key][day] += 1

    def best(self, kind):
        """Prefer more active days, then the earliest start on equal scores."""
        winner = None
        for key in sorted(self.totals):
            days = sorted(self.totals[key])
            left = total = events = 0
            for right, day in enumerate(days):
                if kind == "tv" and right and (day - days[right - 1]).days > 1:
                    left, total, events = right, 0, 0
                total += self.totals[key][day]
                events += self.counts[key][day]
                while kind != "tv" and (day - days[left]).days >= WEEK:
                    total -= self.totals[key][days[left]]
                    events -= self.counts[key][days[left]]
                    left += 1
                active = right - left + 1
                score = active if kind == "tv" else total
                if events < MIN_REPEATS or (kind == "tv" and active < MIN_REPEATS):
                    continue
                rank = (score, active, -days[left].toordinal())
                if winner is None or rank > winner[0]:
                    winner = (rank, key, days[left], day)
        if not winner:
            return None
        (score, _, _), key, start, end = winner
        value = {
            "tv": f"{score} days in a row",
            "youtube": f"{score:,} views",
            "music": f"{score:,} plays",
            "game": minutes_to_hhmm(score),
        }[kind]
        dates = _label(start)
        if start != end:
            dates += f" \N{EN DASH} {_label(end)}"
        return key, {
            "kind": kind,
            "value": value,
            "dates": dates,
        }
