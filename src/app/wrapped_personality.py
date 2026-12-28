"""Personalities based on recorded activities, not provider metadata."""

from collections import Counter

from app.models import Status
from app.wrapped_trends import _transitions


def personality(summary, titles, tracked, start, end):
    """Apply the first matching rule. Omit a profile when evidence is sparse."""
    total = summary["activity_count"]
    days = summary["active_days"]
    if total < 10 or days < 3:
        return None

    counts = Counter()
    for month in summary["months"]:
        counts.update(month["activities"])
    formats = len(counts)
    habits = summary.get("habits")
    shown = sum(len(ids) for ids in tracked.values())
    stats = (days, "active days")
    activities = (total, "activities")

    def profile(name, reason, *facts):
        return {"name": name, "reason": reason, "facts": [
            {"value": value, "label": label} for value, label in facts
        ]}

    if shown >= 5:
        finished = sum(
            status == Status.COMPLETED
            for model, ids in tracked.items()
            for status, _ in _transitions(model, ids, start, end).values()
        )
        if finished / shown >= .8:
            return profile("The Completionist", "You finished most of the shows, games and reading titles you tracked.",
                           (finished, "completed"), (shown, "tracked titles"), (f"{finished / shown:.0%}", "finish rate"))

    if habits:
        night = sum(row["count"] for i, row in enumerate(habits["hours"]) if i >= 21 or i < 5)
        if night * 2 > habits["sample"]:
            return profile("The Night Owl", "Most of your timed activities happened between 9 pm and 5 am.",
                           (night, "after dark"), (habits["sample"], "timed activities"), (habits["peak_hour"], "peak hour"))

    runs = summary["series"].get("marathons", [])
    if len(runs) >= 3:
        return profile("The Binge Master", "You made a habit of watching three or more episodes in a row.",
                       (runs[0]["count"], "longest run in episodes"), (counts["tv"], "TV episodes"), stats)

    if counts["music"] * 2 > total:
        return profile("The Soundtrack", "Listening sessions made up most of your activity.",
                       (counts["music"], "music sessions"), activities, stats)
    if titles:
        favorite = max(titles.values())
        if favorite * 2 > total:
            return profile("The Loyal Fan", "More than half your activities came from a single title or channel.",
                           (favorite, "visits to your favorite"), activities, stats)
    if counts["youtube"] * 2 > total:
        return profile("The Channel Surfer", "You watched more YouTube videos than all your other activities combined.",
                       (counts["youtube"], "video views"), activities, stats)
    largest = max(counts.values())
    if formats >= 3 and largest / total <= .4:
        return profile("The All-Rounder", "You split your time across formats without letting one dominate your activity.",
                       (formats, "formats"), (f"{largest / total:.0%}", "largest activity share"), activities)
    if formats >= 4 and len(titles) >= 10:
        return profile("The Explorer", "You explored a wide range of titles and formats.",
                       (formats, "formats"), (len(titles), "titles and channels"), stats)
    return None
