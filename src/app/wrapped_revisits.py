"""First and last activities and repeat viewings in a single annual recap."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import pairwise

from django.db.models import Max
from django.utils import timezone

from app.metadata import display_metadata
from app.series_identity import series_report
from app.models import (
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    Item,
    MangaSession,
    Movie,
)
from app.providers.youtube import video_id_from_thumbnail

CATEGORIES = {
    Movie: "Movies",
    Episode: "TV episodes",
    "youtube": "YouTube",
    GameSession: "Games",
    BookSession: "Books",
    ComicSession: "Comics",
    MangaSession: "Manga",
}


@dataclass(slots=True)
class _Entry:
    item: Item
    detail: str = ""

    def card(self, user):
        item = display_metadata(self.item, user)
        return {"title": item.title, "image": item.image, "detail": self.detail}


class Revisits:
    """Keep category endpoints and the dates needed for consecutive viewing gaps."""

    def __init__(self, user, start):
        """Limit comparisons to the owner's viewing history."""
        self.user = user
        self.start = start
        self.first = {}
        self.last = {}
        self.titles = {}
        self.dates = defaultdict(list)

    def add(self, event, category, stamp, item, key):
        """Process one event without relying on the database iteration order."""
        detail = ""
        if category is Episode:
            key = event.item_id
            season = event.related_season.item.season_number
            number = event.item.episode_number
            if season is not None and number is not None:
                detail = f"S{season:02}E{number:02}"
                key = (item.pk, season, number)
        elif category is MangaSession:
            detail = f"Chapter {event.chapter_number}"
        entry = _Entry(item, detail)
        order = (stamp, event.pk)
        if category not in self.first or order < self.first[category][0]:
            self.first[category] = order, entry
        if category not in self.last or order > self.last[category][0]:
            self.last[category] = order, entry
        if category in (Movie, Episode, "youtube"):
            identity = (category, key)
            self.dates[identity].append(stamp)
            self.titles[identity] = entry

    def milestones(self):
        """Show a single card for a category logged only once."""

        def dated(entry):
            (stamp, _), title = entry
            day = timezone.localdate(stamp)
            return {
                **title.card(self.user),
                "date": day.strftime("%b %d").replace(" 0", " "),
            }

        rows = []
        for category, label in CATEGORIES.items():
            if category not in self.first:
                continue
            first, last = self.first[category], self.last[category]
            rows.append(
                {
                    "label": label,
                    "first": dated(first),
                    "last": dated(last) if first[0] != last[0] else None,
                },
            )
        return rows if len(rows) > 1 or any(row["last"] for row in rows) else []

    def _prior(self):
        """Fetch just the latest watch before January for each catalog entry."""
        if Movie in self.first:
            movies = Movie.objects.filter(user=self.user, end_date__lt=self.start)
            for row in (
                movies.order_by()
                .values("item_id")
                .annotate(latest=Max("end_date"))
                .iterator()
            ):
                yield (Movie, row["item_id"]), row["latest"]
        if Episode in self.first or "youtube" in self.first:
            episodes = (
                Episode.objects.filter(
                    related_season__user=self.user,
                    item__isnull=False,
                    end_date__lt=self.start,
                )
                .order_by()
                .values(
                    "item_id",
                    "item__source",
                    "item__youtube_video_id",
                    "item__image",
                    "related_season__item__season_number",
                    "item__episode_number",
                    show=series_report(self.user).title("item_id"),
                )
                .annotate(latest=Max("end_date"))
            )
            for row in episodes.iterator():
                key = row["item_id"]
                if row["item__source"] == "youtube":
                    key = (
                        row["item__youtube_video_id"]
                        or video_id_from_thumbnail(row["item__image"])
                        or key
                    )
                    yield ("youtube", key), row["latest"]
                else:
                    season = row["related_season__item__season_number"]
                    number = row["item__episode_number"]
                    if None not in (row["show"], season, number):
                        key = (row["show"], season, number)
                    yield (Episode, key), row["latest"]

    def _latest_prior_watches(self):
        # A legacy thumbnail and an explicit video ID can identify the same video.
        prior = {}
        for key, stamp in self._prior():
            if key in self.dates and (key not in prior or stamp > prior[key]):
                prior[key] = stamp
        return prior

    def summary(self):
        """Count each repeat once, including returns to previously watched titles."""
        if not self.dates:
            return None
        prior = self._latest_prior_watches()
        repeats = Counter()
        series = Counter()
        longest = None
        for key, dates in self.dates.items():
            ordered = sorted(dates)
            if key in prior:
                ordered.insert(0, prior[key])
            if len(ordered) == 1:
                continue
            repeats[key] = len(ordered) - 1
            if key[0] is Episode:
                series[self.titles[key].item.pk] += repeats[key]
            for before, after in pairwise(ordered):
                gap = timezone.localdate(after) - timezone.localdate(before)
                if longest is None or (gap, after) > (longest[0], longest[3]):
                    longest = gap, key, before, after
        if not repeats:
            return None
        gap, key, before, after = longest
        return {
            "count": repeats.total(),
            "winners": self._winners(repeats, series),
            "longest": {
                **self.titles[key].card(self.user),
                "days": gap.days,
                "from_date": timezone.localdate(before).strftime("%b %d, %Y"),
                "to_date": timezone.localdate(after).strftime("%b %d, %Y"),
            }
            if gap.days
            else None,
        }

    def _winners(self, repeats, series):
        winners = []
        for category in (Movie, Episode, "youtube"):
            keys = [key for key in repeats if key[0] == category]
            if keys:
                best = min(keys, key=lambda key: (-repeats[key], str(key[1])))
                winners.append(
                    {
                        **self.titles[best].card(self.user),
                        "label": CATEGORIES[category],
                        "count": repeats[best],
                    },
                )
        if series:
            best = min(series, key=lambda pk: (-series[pk], pk))
            show = next(
                entry.item
                for key, entry in self.titles.items()
                if key[0] is Episode and entry.item.pk == best
            )
            winners.append(
                {
                    **_Entry(show).card(self.user),
                    "label": "Series",
                    "count": series[best],
                },
            )
        return winners
