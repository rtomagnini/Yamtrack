def get_watch_time_distribution_pie_chart_data(user_media, user=None, start_date=None, end_date=None):
    """Aggregate total watch time (in minutes) by media type for pie chart."""
    from . import media_type_config
    from .templatetags import app_tags
    from app.models import MediaTypes, ComicSession, GameSession, BookSession
    chart_data = {
        "labels": [],
        "datasets": [
            {
                "data": [],
                "backgroundColor": [],
            },
        ],
    }
    media_types = [MediaTypes.TV.value, MediaTypes.YOUTUBE.value, MediaTypes.MOVIE.value, MediaTypes.COMIC.value, MediaTypes.MANGA.value, MediaTypes.GAME.value, MediaTypes.BOOK.value]
    total_minutes = 0
    media_type_minutes = {}
    for media_type in media_types:
        queryset = user_media.get(media_type)
        if queryset is not None:
            if media_type == MediaTypes.MOVIE.value:
                # For movies, sum item__runtime for all watched movies
                minutes = queryset.select_related("item").aggregate(total=models.Sum(runtime_expression(user)))["total"] or 0
            elif media_type == MediaTypes.COMIC.value:
                # For comics, sum minutes from ComicSession filtered by date
                if user:
                    session_filters = {'comic__user': user}
                    if start_date is not None and end_date is not None:
                        session_filters['session_date__range'] = (start_date, end_date)
                    minutes = ComicSession.objects.filter(**session_filters).aggregate(total=models.Sum("minutes"))["total"] or 0
                else:
                    minutes = queryset.aggregate(total=models.Sum("reading_time"))["total"] or 0
            elif media_type == MediaTypes.MANGA.value:
                minutes = (
                    manga_sessions(user, start_date, end_date).aggregate(total=models.Sum("minutes"))["total"]
                    if user else queryset.aggregate(total=models.Sum("reading_time"))["total"]
                ) or 0
            elif media_type == MediaTypes.GAME.value:
                # For games, sum minutes from GameSession filtered by date
                if user:
                    session_filters = {'game__user': user}
                    if start_date is not None and end_date is not None:
                        session_filters['session_date__range'] = (start_date, end_date)
                    minutes = GameSession.objects.filter(**session_filters).aggregate(total=models.Sum("minutes"))["total"] or 0
                else:
                    minutes = queryset.aggregate(total=models.Sum("play_time"))["total"] or 0
            elif media_type == MediaTypes.BOOK.value:
                # For books, sum minutes from BookSession filtered by date
                if user:
                    session_filters = {'book__user': user}
                    if start_date is not None and end_date is not None:
                        session_filters['session_date__range'] = (start_date, end_date)
                    minutes = BookSession.objects.filter(**session_filters).aggregate(total=models.Sum("minutes"))["total"] or 0
                else:
                    minutes = queryset.aggregate(total=models.Sum("reading_time"))["total"] or 0
            else:
                # For TV/YouTube, sum item__runtime for all watched episodes
                minutes = queryset.select_related("item").aggregate(total=models.Sum(runtime_expression(user)))["total"] or 0
            media_type_minutes[media_type] = minutes
            total_minutes += minutes
        else:
            media_type_minutes[media_type] = 0
    legend_labels = []
    for media_type in media_types:
        minutes = media_type_minutes[media_type]
        if minutes > 0:
            label = app_tags.media_type_readable(media_type)
            hours = minutes // 60
            mins = minutes % 60
            time_str = f"{hours}h{mins:02d}m" if hours else f"{mins}m"
            # Pie chart label: name only
            chart_data["labels"].append(label)
            # Legend label: name (time only)
            legend_labels.append(f"{label} ({time_str})")
            chart_data["datasets"][0]["data"].append(minutes)
            chart_data["datasets"][0]["backgroundColor"].append(media_type_config.get_stats_color(media_type))
    chart_data["legend_labels"] = legend_labels
    return chart_data


def category_rankings(user, user_media, start, end):
    """Compute both rankings from one grouped query per category."""
    from app.models import Item

    sessions = GameSession.objects.filter(game__user=user)
    if start and end:
        sessions = sessions.filter(session_date__range=(start, end))

    rankings = []
    for heading, slug, unit, rows, parent in (
        ("Games", "games", "Sessions", sessions, "game__item"),
        ("TV Shows", "tv-shows", "Episodes", user_media["tv"], "related_season__related_tv__item"),
        ("YouTube Channels", "youtube-channels", "Videos", user_media["youtube"], "related_season__related_tv__item"),
    ):
        report = series_report(user) if slug == "tv-shows" else None
        groups = list(rows.values(
            parent_id=report.title("item_id") if report else models.F(f"{parent}_id"),
            parent_title=report.title("item__title") if report else models.F(f"{parent}__title"),
        ).annotate(plays=models.Count("pk"), minutes=models.Sum(_duration(rows, user))).order_by())
        if not groups:
            continue
        modes = []
        for metric, field, label in (("items", "plays", unit), ("time", "minutes", "Time")):
            top = heapq.nsmallest(
                5, (row for row in groups if row[field] and row[field] > 0),
                key=lambda row: (-row[field], row["parent_title"], row["parent_id"]),
            )
            modes.append({
                "metric": metric, "unit": label,
                "entries": [
                    {"item_id": row["parent_id"], "title": row["parent_title"], "value": row[field]}
                    for row in top
                ],
            })
        rankings.append({"heading": heading, "id": f"top-{slug}", "modes": modes})
    # Fetch only the winners, sharing artwork between categories and ranking modes.
    entries = [entry for group in rankings for mode in group["modes"] for entry in mode["entries"]]
    items = Item.objects.in_bulk({entry["item_id"] for entry in entries if entry["item_id"]})
    for entry in entries:
        item = items.get(entry["item_id"])
        if item:
            effective = display_metadata(item, user)
            entry.update(title=effective.title, image=effective.image)
    return rankings


def _duration(queryset, user):
    return runtime_expression(user) if queryset.model in (Episode, Movie) else models.F("minutes")


def _sum_ms(rows, user):
    if rows.model is SpotifyListen:
        return models.Sum(TRACK_TIME)
    return models.Sum(_duration(rows, user)) * 60000


def get_time_leaders(user, start_date, end_date, limit=5):
    """Combine seasons under their show and sessions under their title."""
    from app.models import Item

    titles = {
        Movie: "item_id",
        ComicSession: "comic__item_id",
        BookSession: "book__item_id",
        GameSession: "game__item_id",
        MangaSession: "manga__item_id",
    }
    groups = []
    for rows, field in get_consumption_querysets(user):
        if start_date and end_date:
            rows = rows.filter(**{f"{field}__range": (start_date, end_date)})
        title = (
            series_report(user).title("item_id") if rows.model is Episode
            else models.F(titles[rows.model])
        )
        groups.append(
            rows.order_by().values(title_id=title)
            .annotate(duration=models.Sum(_duration(rows, user))).filter(duration__gt=0)
        )
    ranking = list(groups[0].union(*groups[1:], all=True).order_by("-duration", "title_id")[:limit])
    items = Item.objects.in_bulk(row["title_id"] for row in ranking)
    return [
        {"item": display_metadata(items[row["title_id"]], user), "minutes": row["duration"]}
        for row in ranking if row["title_id"] in items
    ]


def get_watch_time_timeseries(user, start_date, end_date, *, music_history=None):
    """Aggregate once per local day, including activity without a known duration."""
    start = timezone.localdate(start_date) if start_date else None
    end = timezone.localdate(end_date) if end_date else None
    span = (end - start).days + 1 if start and end else None
    group = "month" if not span or span > 180 else "week" if span > 30 else "day"
    chart_start = min(start, end - datetime.timedelta(days=29)) if group == "day" else start
    previous = previous_start = None
    query_start = chart_start
    if span and span > 0 and start.toordinal() > span:
        previous = 0
        previous_start = start - datetime.timedelta(days=span)
        query_start = min(chart_start, previous_start)

    def bucket(day):
        if group == "month":
            return day.replace(day=1)
        if group == "week":
            return day - datetime.timedelta(days=day.weekday())
        return day

    elapsed_ms = defaultdict(int)
    activities = defaultdict(int)
    since = music.midnight(query_start) if query_start else None
    for session in music.period_sessions(user, since, end_date, music_history):
        day = session.end.date()
        if previous_start and previous_start <= day < start:
            previous += session.ms
        if not chart_start or day >= chart_start:
            key = bucket(day)
            elapsed_ms[key] += session.ms
            activities[key] += 1
    for rows, field in get_consumption_querysets(user):
        if since:
            rows = rows.filter(**{f"{field}__gte": since})
        if end_date:
            rows = rows.filter(**{f"{field}__lte": end_date})
        daily = rows.order_by().values(day=TruncDate(field)).annotate(
            duration=_sum_ms(rows, user), count=models.Count("pk"),
        )
        for row in daily:
            day = row["day"]
            duration = row["duration"] or 0
            if previous_start and previous_start <= day < start:
                previous += duration
            if not chart_start or day >= chart_start:
                key = bucket(day)
                elapsed_ms[key] += duration
                activities[key] += row["count"]

    # Keep inactive intervals on the axis so gaps remain visible.
    first = bucket(chart_start) if chart_start else min(elapsed_ms, default=None)
    last = bucket(end) if end else max(elapsed_ms, default=None)
    step = relativedelta(**{group + "s": 1})
    keys = []
    while first and last and first <= last:
        keys.append(first)
        if first == last:
            break
        first += step
    return {
        "labels": [
            max(key, chart_start or key).strftime("%Y-%m" if group == "month" else "%Y-%m-%d")
            for key in keys
        ],
        "datasets": [{"label": "Time", "data": [elapsed_ms[key] // 60000 for key in keys]}],
        "activities": [activities[key] for key in keys],
        "group": group,
        "extended": bool(span and span < 30),
        "previous_minutes": previous // 60000 if previous is not None else None,
    }


import calendar
import datetime
import heapq
import itertools
import logging
from collections import defaultdict
from types import SimpleNamespace

from dateutil.relativedelta import relativedelta
from django.apps import apps
from django.core.paginator import Paginator
from django.db import models
from django.db.models import (
    Prefetch,
    Q,
)
from django.db.models.functions import ExtractHour, RowNumber, TruncDate
from django.utils import timezone

from app import media_type_config, music
from app.music import TRACK_TIME
from app.series_identity import series_report
from integrations.models import SpotifyListen
from app.metadata import display_metadata, runtime_expression
from app.models import (
    TV,
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    MangaSession,
    MediaManager,
    MediaTypes,
    Movie,
    Season,
    Status,
)
from app.templatetags import app_tags

logger = logging.getLogger(__name__)


def manga_sessions(user, start_date=None, end_date=None):
    """Get a user's chapter reads within any provided date bounds."""
    sessions = MangaSession.objects.filter(manga__user=user)
    if start_date is not None:
        sessions = sessions.filter(session_date__gte=start_date)
    if end_date is not None:
        sessions = sessions.filter(session_date__lte=end_date)
    return sessions


def get_consumption_querysets(user):
    """Return the querysets and date fields counted as consumed items."""
    return (
        (series_report(user).watches(), "end_date"),
        (Movie.objects.filter(user=user, end_date__isnull=False), "end_date"),
        (ComicSession.objects.filter(comic__user=user), "session_date"),
        (GameSession.objects.filter(game__user=user), "session_date"),
        (BookSession.objects.filter(book__user=user), "session_date"),
        (manga_sessions(user), "session_date"),
    )


def _statistics_sources(user):
    return (*get_consumption_querysets(user), (SpotifyListen.objects.filter(user=user), "ended_at"))


def get_user_media(user, start_date, end_date, *, listening_sessions=None):
    """Get all media items and their counts for a user within date range."""
    user_media = media_querysets(user, start_date, end_date)
    media_count = {kind: rows.count() for kind, rows in timeline_sources(
        user_media, user, start_date, end_date,
    ).items()}
    media_count["total"] = sum(media_count.values())

    logger.info(
        "%s - Retrieved media %s",
        user,
        "for all time" if start_date is None else f"from {start_date} to {end_date}",
    )
    consumption = get_consumption_querysets(user)
    if start_date is not None or end_date is not None:
        querysets = tuple(
            queryset.filter(**{f"{field}__range": (start_date, end_date)})
            for queryset, field in consumption
        )
    else:
        querysets = tuple(queryset for queryset, _ in consumption)
    if listening_sessions is None:
        listening_sessions = music.period_sessions(user, start_date, end_date)
    items_watched = len(listening_sessions)
    total_ms = sum(s.ms for s in listening_sessions)
    for rows in querysets:
        totals = rows.aggregate(count=models.Count("pk"), duration=_sum_ms(rows, user))
        items_watched += totals["count"]
        total_ms += totals["duration"] or 0

    return user_media, media_count, items_watched, total_ms // 60000


def get_media_type_distribution(media_count):
    """Get data formatted for Chart.js pie chart."""
    # Define colors for each media type
    # Format for Chart.js
    chart_data = {
        "labels": [],
        "datasets": [
            {
                "data": [],
                "backgroundColor": [],
            },
        ],
    }

    allowed_types = [
        MediaTypes.TV.value,
        MediaTypes.YOUTUBE.value,
        MediaTypes.MOVIE.value,
        MediaTypes.ANIME.value,
        MediaTypes.COMIC.value,
        MediaTypes.MANGA.value,
        MediaTypes.BOOK.value,
        MediaTypes.GAME.value,
    ]
    total = sum(media_count.get(mt, 0) for mt in allowed_types)
    for media_type in allowed_types:
        count = media_count.get(media_type, 0)
        if count > 0:
            label = app_tags.media_type_readable(media_type)
            percent = (count / total * 100) if total else 0
            chart_data["labels"].append(f"{label} ({percent:.1f}%)")
            chart_data["datasets"][0]["data"].append(count)
            chart_data["datasets"][0]["backgroundColor"].append(
                media_type_config.get_stats_color(media_type),
            )
    return chart_data


def get_status_distribution(user_media, user=None, start_date=None, end_date=None):
    """Show the current tracking status of titles active during the period."""
    labels = []
    datasets = {
        status: {"label": status, "backgroundColor": get_status_color(status), "data": [], "total": 0}
        for status in Status.values
    }
    sessions = {"comic": ComicSession, "game": GameSession, "book": BookSession, "manga": MangaSession}
    for kind, rows in user_media.items():
        if rows.model is Episode:
            parent = series_report(user).title("pk") if user and kind == "tv" else models.F("related_season__related_tv_id")
            rows = TV.objects.filter(pk__in=rows.order_by().values(show_id=parent))
        elif user and kind in sessions:
            activity = sessions[kind].objects.filter(**{f"{kind}__user": user})
            if start_date and end_date:
                activity = activity.filter(session_date__range=(start_date, end_date))
            rows = rows.model.objects.filter(pk__in=activity.values(f"{kind}_id"))
        counts = dict(rows.order_by().values_list("status").annotate(n=models.Count("item_id", distinct=True)))
        if not counts:
            continue
        labels.append(app_tags.media_type_readable(kind))
        for status, dataset in datasets.items():
            count = counts.get(status, 0)
            dataset["data"].append(count)
            dataset["total"] += count
    return {
        "labels": labels,
        "datasets": list(datasets.values()),
        "total_completed": datasets[Status.COMPLETED]["total"],
    }


def get_status_pie_chart_data(status_distribution):
    """Combine the counts from all categories for each status."""
    totals = [series for series in status_distribution["datasets"] if series["total"]]
    return {
        "labels": [series["label"] for series in totals],
        "datasets": [{
            "data": [series["total"] for series in totals],
            "backgroundColor": [series.get("backgroundColor") or series.get("background_color") for series in totals],
        }],
    }


def get_score_distribution(user_media):
    """Get score distribution for each media type within date range."""
    distribution = {}
    total_scored = 0
    total_score_sum = 0

    top_rated = []
    top_rated_count = 14
    counter = itertools.count()  # Ensures stable sorting for equal scores
    score_range = range(11)

    for media_type, media_list in user_media.items():
        score_counts = dict.fromkeys(score_range, 0)
        # Solo filtrar por score si el modelo tiene ese campo
        model = getattr(media_list, 'model', None)
        if model and 'score' in [f.name for f in model._meta.get_fields()]:
            scored_media = media_list.exclude(score__isnull=True).select_related("item")
        else:
            scored_media = []

        for media in scored_media:
            if len(top_rated) < top_rated_count:
                heapq.heappush(
                    top_rated,
                    (float(media.score), next(counter), media),
                )
            else:
                heapq.heappushpop(
                    top_rated,
                    (float(media.score), next(counter), media),
                )

            binned_score = int(media.score)
            score_counts[binned_score] += 1
            total_scored += 1
            total_score_sum += media.score

        distribution[media_type] = score_counts

    average_score = (
        round(total_score_sum / total_scored, 2) if total_scored > 0 else None
    )

    top_rated_media = [
        media for _, _, media in sorted(top_rated, key=lambda x: (-x[0], x[1]))
    ]

    top_rated_media = _annotate_top_rated_media(top_rated_media)

    return {
        "labels": [str(score) for score in score_range],
        "datasets": [
            {
                "label": app_tags.media_type_readable(media_type),
                "data": [distribution[media_type][score] for score in score_range],
                "background_color": media_type_config.get_stats_color(media_type),
            }
            for media_type in distribution
        ],
        "average_score": average_score,
        "total_scored": total_scored,
    }, top_rated_media


def _annotate_top_rated_media(top_rated_media):
    """Apply prefetch_related and annotate max_progress for top rated media."""
    if not top_rated_media:
        return top_rated_media

    # Group by media type to batch database operations
    media_by_type = {}
    for media in top_rated_media:
        media_type = media.item.media_type
        if media_type not in media_by_type:
            media_by_type[media_type] = []
        media_by_type[media_type].append(media)

    media_manager = MediaManager()

    for media_type, media_list in media_by_type.items():
        model = apps.get_model(app_label="app", model_name=media_type)
        media_ids = [media.id for media in media_list]

        # Fetch fresh instances with proper relationships and annotations
        queryset = model.objects.filter(id__in=media_ids)
        queryset = media_manager._apply_prefetch_related(queryset, media_type)
        media_manager.annotate_max_progress(queryset, media_type)

        prefetched_media_map = {media.id: media for media in queryset}

        # Replace original instances with enhanced ones
        for i, media in enumerate(top_rated_media):
            if media.item.media_type == media_type:
                top_rated_media[i] = prefetched_media_map[media.id]

    return top_rated_media


def get_status_color(status):
    """Get the color for the status of the media."""
    colors = {
        Status.IN_PROGRESS.value: media_type_config.get_stats_color(
            MediaTypes.EPISODE.value,
        ),
        Status.COMPLETED.value: media_type_config.get_stats_color(
            MediaTypes.TV.value,
        ),
        Status.PLANNING.value: media_type_config.get_stats_color(
            MediaTypes.ANIME.value,
        ),
        Status.PAUSED.value: media_type_config.get_stats_color(
            MediaTypes.MOVIE.value,
        ),
        Status.DROPPED.value: media_type_config.get_stats_color(
            MediaTypes.MANGA.value,
        ),
    }
    return colors.get(status, "rgba(201, 203, 207)")


TIMELINE_PAGE_SIZE = 24
SESSION_MODELS = {
    "game": GameSession, "book": BookSession, "comic": ComicSession, "manga": MangaSession,
}


def media_querysets(user, start, end):
    """Build the period queries without evaluating any dashboard aggregates."""
    episodes = series_report(user).watches().filter(item__media_type=MediaTypes.EPISODE)
    if start and end:
        episodes = episodes.filter(end_date__range=(start, end))
    result = {
        "tv": episodes.filter(item__source__in=["tmdb", "manual"]),
        "youtube": episodes.filter(item__source="youtube"),
    }
    for kind in ("movie", "anime", "comic", "manga", "book", "game"):
        rows = apps.get_model("app", kind).objects.filter(user=user)
        if kind == "manga":
            rows = rows.filter(pk__in=manga_sessions(user, start, end).values("manga_id"))
        elif kind in SESSION_MODELS:
            rows = rows.filter(progress__gt=0)
            if start and end:
                rows = rows.filter(progressed_at__range=(start, end))
        else:
            rows = rows.filter(end_date__isnull=False)
            if start and end:
                rows = rows.filter(end_date__range=(start, end))
        result[kind] = rows
    return result


def timeline_sources(user_media, user, start, end):
    sources = dict(user_media)
    for kind, model in SESSION_MODELS.items():
        if kind not in sources:
            continue
        rows = model.objects.filter(**{f"{kind}__user": user})
        if start and end:
            rows = rows.filter(session_date__range=(start, end))
        sources[kind] = rows
    return sources


def timeline_page(user, start, end, kind, number):
    """Page a narrow union first, then load only the matching cards."""
    sources = timeline_sources(media_querysets(user, start, end), user, start, end)
    if kind:
        if kind not in sources:
            raise ValueError("Invalid timeline category")
        sources = {kind: sources[kind]}
    queries = []
    for key, rows in sources.items():
        field = "session_date" if key in SESSION_MODELS else "end_date"
        # Session numbers are relative to the whole selected range, not a page.
        position = models.Window(RowNumber(), order_by=[models.F(field).asc(), models.F("pk").asc()]) if key in ("game", "book") else models.Value(0)
        queries.append(rows.order_by().values(
            card_id=models.F("pk"), occurred=models.F(field), category=models.Value(key), position=position,
        ))
    index = queries[0].union(*queries[1:], all=True) if len(queries) > 1 else queries[0]
    page = Paginator(index.order_by("-occurred", "category", "-card_id"), TIMELINE_PAGE_SIZE).get_page(number)
    selected = defaultdict(dict)
    for entry in page:
        selected[entry["category"]][entry["card_id"]] = entry["position"]
    return _timeline_cards(sources, user, selected), page


def get_timeline(user_media, start_date=None, end_date=None, user=None):
    """Group a small selection without an extra pagination query."""
    return _timeline_cards(timeline_sources(user_media, user, start_date, end_date), user)


def _timeline_cards(sources, user, selected=None):
    cards = []
    for kind, rows in sources.items():
        if selected is not None:
            if kind not in selected:
                continue
            rows = rows.filter(pk__in=selected[kind])
        if kind in SESSION_MODELS:
            sessions = rows.select_related(f"{kind}__item").order_by("session_date", "pk")
            for number, session in enumerate(sessions, 1):
                parent = getattr(session, kind)
                card = SimpleNamespace(
                    item=display_metadata(parent.item, user), end_date=session.session_date,
                    progressed_at=session.session_date, runtime=session.minutes, user=user,
                    media_type=f"{kind}_session",
                )
                setattr(card, f"{kind}_id", parent.pk)
                if kind == "manga":
                    card.media_type = "manga_chapter"
                    card.chapter_number = session.chapter_number
                elif kind == "comic":
                    card.media_type = "comic_issue"
                    card.issue_number = session.issues_read
                else:
                    card.session_number = selected[kind][session.pk] if selected is not None else number
                cards.append(card)
        else:
            for card in rows.select_related("item"):
                if card.end_date:
                    card.item = display_metadata(card.item, user)
                    if getattr(card, "runtime", None) is None:
                        card.runtime = card.item.runtime
                    cards.append(card)
    timeline = defaultdict(list)
    for card in sorted(cards, key=lambda row: row.end_date, reverse=True):
        day = timezone.localdate(card.end_date)
        timeline[f"{calendar.month_name[day.month]} {day.year}"].append(card)
    return dict(timeline)


def get_daily_consumption(user, hours=None, start=None, end=None, *, music_history=None):
    """Count watched episodes and movies and reading and play sessions by local date."""
    counts = defaultdict(int)
    if music_history is None:
        music_history = music.sessions(music.listens(user))
    for session in music_history:
        day = session.end.date()
        counts[day] += 1
        if hours is not None and (not start or day >= start) and (not end or day <= end):
            hours[session.start.hour] += 1
    for queryset, field in get_consumption_querysets(user):
        fields = {"day": TruncDate(field)}
        if hours is not None:
            # Streaks need every date, but only the selected period needs hourly detail.
            hour = ExtractHour(field)
            if start:
                since = timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))
                hour = models.Case(models.When(**{f"{field}__gte": since}, then=hour))
            fields["local_hour"] = hour
        days = queryset.order_by().values(**fields).annotate(count=models.Count("pk"))
        for day in days:
            date = day["day"]
            counts[date] += day["count"]
            if hours is not None and (not start or date >= start) and date <= end:
                hours[day["local_hour"]] += day["count"]
    return counts


def get_activity_data(user, start_date, end_date, *, music_history=None):
    """Build a weekly calendar and streaks from daily consumption."""
    today = timezone.localdate()
    end_date = end_date or timezone.localtime()
    end_day = end_date.date()
    hours = [0] * 24
    start = start_date.date() if start_date else None
    # Patterns use at least 30 inclusive calendar days. All-time stays unbounded.
    pattern_start = min(start, end_day - datetime.timedelta(days=29)) if start else None
    date_counts = get_daily_consumption(user, hours, pattern_start, end_day, music_history=music_history)

    if start_date is None:
        first_day = min((day for day in date_counts if day <= min(today, end_day)), default=end_day)
    else:
        first_day = min(start_date.date(), end_day - datetime.timedelta(days=89))

    period_start = start or first_day
    span = max(1, (end_day - period_start).days + 1)
    period = {day: n for day, n in date_counts.items() if period_start <= day <= end_day and n}
    total = sum(period.values())
    previous = previous_start = previous_end = None
    if start and start.toordinal() > span:
        previous_start = start - datetime.timedelta(days=span)
        previous_end = start - datetime.timedelta(days=1)
        previous = sum(n for day, n in date_counts.items() if previous_start <= day <= previous_end)

    extended = pattern_start is not None and pattern_start < start
    pattern_days = period
    if extended:
        pattern_days = {day: n for day, n in date_counts.items() if pattern_start <= day <= end_day and n}

    weekdays = [0] * 7
    monthly = defaultdict(int)
    for day, count in pattern_days.items():
        weekdays[day.weekday()] += count
        monthly[day.replace(day=1)] += count
    month_bars = []
    if pattern_days:
        # Keep inactive months visible so gaps do not look like continuous activity.
        first_month = (pattern_start or period_start).replace(day=1)
        months_in_range = (end_day.year - first_month.year) * 12 + end_day.month - first_month.month + 1
        for offset in range(months_in_range):
            month = first_month + relativedelta(months=offset)
            month_bars.append((month.strftime("%b %Y"), monthly[month]))

    monday = first_day - datetime.timedelta(days=first_day.weekday())
    sunday = end_day + datetime.timedelta(days=6 - end_day.weekday())
    days = [monday + datetime.timedelta(days=i) for i in range((sunday - monday).days + 1)]

    positive_counts = sorted({date_counts.get(day, 0) for day in days if day <= today} - {0})
    # Spread distinct totals across the color scale so equal counts always match.
    levels = {
        count: 1 + index * 3 // max(len(positive_counts) - 1, 1)
        for index, count in enumerate(positive_counts)
    }

    calendar_days = []
    for day in days:
        count = date_counts.get(day, 0)
        calendar_days.append({
            "date": day.isoformat(),
            "count": count,
            "level": levels.get(count, 0),
            "future": day > today,
        })
    calendar_weeks = [calendar_days[i : i + 7] for i in range(0, len(calendar_days), 7)]
    months = [
        (month, sum(1 for _ in weeks))
        for month, weeks in itertools.groupby(days[::7], key=lambda day: day.strftime("%b"))
    ]

    pattern_since = timezone.make_aware(datetime.datetime.combine(pattern_start, datetime.time.min)) if pattern_start else None
    most_active_day, day_percentage = calculate_day_of_week_stats(user, pattern_since, end_date)
    current_streak, longest_streak = calculate_streaks(
        {day: count for day, count in date_counts.items() if day <= today},
        today,
    )

    return {
        "calendar_weeks": calendar_weeks,
        "previous": previous,
        "previous_start": previous_start,
        "previous_end": previous_end,
        "difference": total - previous if previous is not None else None,
        "average": total / span,
        "peak_hour": hours.index(max(hours)) if any(hours) else None,
        "active_days": len(period),
        "pattern_active_days": len(pattern_days),
        "pattern_start": pattern_start,
        "peak": max(pattern_days, key=pattern_days.get, default=None),
        "peak_count": max(pattern_days.values(), default=0),
        "extended": extended,
        "patterns": [
            ("By weekday", list(zip(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), weekdays)), max(weekdays)),
            ("By hour", [(f"{h:02d}", n) for h, n in enumerate(hours)], max(hours)),
            ("By month", month_bars, max(monthly.values(), default=0)),
        ],
        "months": months,
        "max_items": positive_counts[-1] if positive_counts else 0,
        "legend_levels": sorted(set(levels.values())),
        "stats": {
            "most_active_day": most_active_day,
            "most_active_day_percentage": day_percentage,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
        },
    }


def calculate_day_of_week_stats(user, start_date, end_date):
    """Use local session dates and corrected runtimes for the busiest weekday."""
    from django.db.models.functions import ExtractIsoWeekDay

    totals = [0] * 7
    for rows, field in _statistics_sources(user):
        if start_date:
            rows = rows.filter(**{f"{field}__gte": start_date})
        if end_date:
            rows = rows.filter(**{f"{field}__lte": end_date})
        groups = rows.order_by().values(weekday=ExtractIsoWeekDay(field)).annotate(
            duration=_sum_ms(rows, user),
        )
        for row in groups:
            totals[row["weekday"] - 1] += row["duration"] or 0
    peak = max(totals)
    if not peak:
        return None, 0
    return calendar.day_name[totals.index(peak)], round(100 * peak / sum(totals))


def calculate_streaks(date_counts, end_date):
    """Calculate current and longest activity streaks."""
    # Get active dates and sort them in descending order (newest first)
    active_dates = sorted(
        [date for date, count in date_counts.items() if count > 0],
        reverse=True,
    )

    if not active_dates:
        return 0, 0

    longest_streak = 1
    streak_count = 1

    # Check if the most recent active date is today/end_date
    is_current = active_dates[0] == end_date

    current_streak = 1 if is_current else 0

    for i in range(1, len(active_dates)):
        # Check if this date is consecutive with the previous one
        if (active_dates[i - 1] - active_dates[i]).days == 1:
            streak_count += 1

            if is_current:
                current_streak += 1
        else:
            longest_streak = max(longest_streak, streak_count)
            streak_count = 1

            if is_current:
                is_current = False

    # Check final streak for longest calculation
    # needed if the last date is today/end_date
    longest_streak = max(longest_streak, streak_count)

    return current_streak, longest_streak
