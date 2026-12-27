"""Personal records for the annual movie, channel, gaming and reading chapters."""

from calendar import month_name
from collections import Counter, defaultdict
from itertools import pairwise

from django.db.models import Max
from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app.metadata import display_metadata
from app.models import Episode, GameSession

RETURN_DAYS = 30


def _date(day):
    return day.strftime("%b %d").replace(" 0", " ")


def _record(label, title, value):
    return {"label": label, "title": title, "value": value}


def _leader(titles, metric):
    return max(titles, key=lambda key: (metric(key), -titles[key].item.pk))


class MediaStories:
    """Track records in the same pass that builds the overall rankings."""

    def __init__(self, user, start):
        """Scope prior history and accumulators to one user and year."""
        self.user = user
        self.start = start
        self.movie_months = Counter()
        self.longest_movie = None
        self.video_days = Counter()
        self.longest_video = None
        self.game_days = defaultdict(set)
        self.longest_play = None
        self.reading_days = defaultdict(set)

    def movie(self, day, item, minutes):
        self.movie_months[day.month] += 1
        if minutes and (
            not self.longest_movie
            or (minutes, -item.pk) > (self.longest_movie[0], -self.longest_movie[1].pk)
        ):
            self.longest_movie = (minutes, item)

    def cinema(self, movies, ratings):
        """One place per title, using the best score recorded in the period."""
        if not movies:
            return None
        rated = sorted(
            movies.keys() & ratings.keys(),
            key=lambda key: (-ratings[key][0], -movies[key].count, key),
        )
        top = []
        for key in rated[:5]:
            score, item = ratings[key]
            film = display_metadata(item, self.user)
            top.append({
                "title": film.title, "image": film.image, "score": f"{score:g}",
                "time": minutes_to_hhmm(film.runtime) if film.runtime else "",
            })
        month = min(self.movie_months, key=lambda m: (-self.movie_months[m], m))
        count = self.movie_months[month]
        records = [_record("Busiest month", month_name[month], f"{count} viewing{'s' if count != 1 else ''}")]
        if self.longest_movie:
            minutes, item = self.longest_movie
            records.append(_record("Longest movie", self._title(item), minutes_to_hhmm(minutes)))
        return {"rated": top, "records": records}

    def video(self, day, item, minutes):
        """Compare individual durations, not accumulated replay minutes."""
        self.video_days[day] += 1
        if minutes and (
            not self.longest_video
            or minutes > self.longest_video[0]
            or (minutes == self.longest_video[0] and item.pk < self.longest_video[1].pk)
        ):
            self.longest_video = (minutes, item)

    def play(self, day, item_id, minutes):
        """Record distinct dates and the longest session, breaking ties by date."""
        self.game_days[item_id].add(day)
        play = (minutes, day, item_id)
        if (
            not self.longest_play
            or minutes > self.longest_play[0]
            or (minutes == self.longest_play[0] and play[1:] < self.longest_play[1:])
        ):
            self.longest_play = play

    def _title(self, item):
        return display_metadata(item, self.user).title

    def youtube_records(self, channels, videos):
        """Compare channels with the user's viewing history before this year."""
        if not channels:
            return []
        records = []
        if self.longest_video:
            minutes, item = self.longest_video
            records.append(
                _record("Longest video", self._title(item), minutes_to_hhmm(minutes)),
            )
        repeated = videos[_leader(videos, lambda key: videos[key].count)]
        if repeated.count > 1:
            records.append(
                _record(
                    "Most replayed",
                    self._title(repeated.item),
                    f"{repeated.count} views",
                ),
            )
        prior = set(
            Episode.objects.filter(
                related_season__user=self.user,
                item__source="youtube",
                end_date__lt=self.start,
            )
            .order_by()
            .values_list("related_season__related_tv__item_id", flat=True)
            .distinct(),
        )
        new = {
            key: row
            for key, row in channels.items()
            if key not in prior and row.minutes
        }
        if new:
            discovery = new[_leader(new, lambda key: new[key].minutes)]
            records.append(
                _record(
                    "First watched this year",
                    self._title(discovery.item),
                    minutes_to_hhmm(discovery.minutes),
                ),
            )
        day = min(self.video_days, key=lambda d: (-self.video_days[d], d))
        if self.video_days[day] > 1:
            records.append(
                _record("Busiest day", _date(day), f"{self.video_days[day]} views"),
            )
        return records

    def gaming(self, games):
        """Summarize playing frequency and breaks between sessions of the same game."""
        if not games:
            return None
        sessions = sum(row.count for row in games.values())
        minutes = sum(row.minutes for row in games.values())
        longest, played_on, game_id = self.longest_play
        records = []
        if longest:
            records.append(
                _record(
                    "Longest session",
                    self._title(games[game_id].item),
                    f"{minutes_to_hhmm(longest)} · {_date(played_on)}",
                ),
            )
        frequent = games[_leader(games, lambda key: games[key].count)]
        if frequent.count > 1:
            records.append(
                _record(
                    "Most sessions",
                    self._title(frequent.item),
                    f"{frequent.count} sessions",
                ),
            )
        regular = _leader(games, lambda key: len(self.game_days[key]))
        days = len(self.game_days[regular])
        if days > 1:
            records.append(
                _record(
                    "Most days played",
                    self._title(games[regular].item),
                    f"{days} days",
                ),
            )
        previous = dict(
            GameSession.objects.filter(
                game__user=self.user,
                session_date__lt=self.start,
            )
            .order_by()
            .values("game__item_id")
            .annotate(last=Max("session_date"))
            .values_list("game__item_id", "last"),
        )
        longest_gap = 0
        for key in sorted(games):
            dates = sorted(self.game_days[key])
            if key in previous:
                dates.insert(0, timezone.localdate(previous[key]))
            for before, after in pairwise(dates):
                gap = (after - before).days
                if gap > longest_gap:
                    longest_gap, comeback = gap, key
        if longest_gap >= RETURN_DAYS:
            records.append(
                _record(
                    "Biggest comeback",
                    self._title(games[comeback].item),
                    f"After {longest_gap} days",
                ),
            )
        return {
            "days": len(set().union(*self.game_days.values())),
            "average": minutes_to_hhmm(round(minutes / sessions)),
            "records": records,
        }
