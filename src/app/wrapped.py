"""Build and persist annual recaps without contacting metadata providers."""

from collections import Counter
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app.metadata import display_metadata, runtime_expression
from app.models import (
    AnnualWrapped,
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    MangaSession,
    Movie,
)
from app.statistics import calculate_streaks, get_consumption_querysets


def publication_date(year):
    """Return the date when the year's recap can be published."""
    return date(year, 12, 28)


def _favorite(user, item, label, value):
    effective = display_metadata(item, user)
    return {
        "label": label,
        "title": effective.title,
        "image": effective.image,
        "value": value,
    }


def _activity(user, year, end):
    start = timezone.make_aware(datetime.combine(date(year, 1, 1), time.min))
    relations = {
        Episode: ("item", "related_season__item", "related_season__related_tv__item"),
        Movie: ("item",),
        GameSession: ("game__item",),
        ComicSession: ("comic__item",),
        MangaSession: ("manga__item",),
        BookSession: ("book__item",),
    }
    for source, date_field in get_consumption_querysets(user):
        model = source.model
        queryset = source.filter(
            **{f"{date_field}__gte": start, f"{date_field}__lt": end},
        ).select_related(*relations[model])
        if model is Episode:
            queryset = queryset.filter(item__isnull=False)
        if model in (Episode, Movie):
            queryset = queryset.annotate(wrapped_runtime=runtime_expression(user))
        for event in queryset.order_by().iterator(chunk_size=500):
            day = timezone.localtime(getattr(event, date_field)).date()
            yield event, model, day


def _build_summary(user, year, end):
    reading_types = {
        ComicSession: ("comic", "Comic issues read"),
        MangaSession: ("manga", "Manga chapters read"),
        BookSession: ("book", "Book reading sessions"),
    }
    counts = dict.fromkeys(
        (
            "Episodes watched",
            "Movies watched",
            "YouTube videos watched",
            "Play sessions",
            "Comic issues read",
            "Manga chapters read",
            "Book reading sessions",
        ),
        0,
    )
    rankings = {"series": Counter(), "channel": Counter(), "game": Counter()}
    ranking_items = {}
    ratings = {}
    days = Counter()
    estimated = recorded = 0

    for event, model, day in _activity(user, year, end):
        days[day] += 1
        if model is Episode:
            is_youtube = event.item.source == "youtube"
            label = "YouTube videos watched" if is_youtube else "Episodes watched"
            group = "channel" if is_youtube else "series"
            media = event.related_season.related_tv or event.related_season
            rankings[group][media.item_id] += 1
            ranking_items[media.item_id] = media.item
            estimated += event.wrapped_runtime or 0
        elif model is Movie:
            label = "Movies watched"
            media = event
            estimated += event.wrapped_runtime or 0
        elif model is GameSession:
            label = "Play sessions"
            media = event.game
            rankings["game"][media.item_id] += event.minutes
            ranking_items[media.item_id] = media.item
            recorded += event.minutes
        else:
            relation, label = reading_types[model]
            media = getattr(event, relation)
            recorded += event.minutes

        counts[label] += event.issues_read if model is ComicSession else 1
        if media.score is not None:
            previous = ratings.get(media.item_id)
            if previous is None or media.score > previous[0]:
                ratings[media.item_id] = media.score, media.item

    monthly = Counter()
    for day, count in days.items():
        monthly[day.month] += count
    peak_month = (
        max(monthly, key=lambda month: (monthly[month], -month)) if monthly else None
    )
    peak_value = monthly[peak_month] if peak_month else 0
    _, longest_streak = calculate_streaks(days, end.date())
    return {
        "activity_count": sum(days.values()),
        "active_days": len(days),
        "longest_streak": longest_streak,
        "counts": [
            {"label": label, "count": count} for label, count in counts.items() if count
        ],
        "estimated_time": minutes_to_hhmm(estimated),
        "recorded_time": minutes_to_hhmm(recorded),
        "estimated_minutes": estimated,
        "recorded_minutes": recorded,
        "favorites": _highlights(user, rankings, ranking_items, ratings),
        "peak_month": date(year, peak_month, 1).strftime("%B") if peak_month else "",
        "months": [
            {
                "label": date(year, month, 1).strftime("%b"),
                "count": monthly[month],
                "height": round(100 * monthly[month] / peak_value) if peak_value else 0,
            }
            for month in range(1, 13)
        ],
    }


def _highlights(user, rankings, items, ratings):
    favorites = []
    for group, label, unit in (
        ("series", "Most-watched show", "episodes"),
        ("channel", "Most-watched channel", "videos"),
        ("game", "Most-played game", None),
    ):
        ranking = rankings[group]
        if ranking:
            item_id = max(ranking, key=lambda pk: (ranking[pk], -pk))
            count = ranking[item_id]
            value = f"{count} {unit}" if unit else minutes_to_hhmm(count)
            favorites.append(_favorite(user, items[item_id], label, value))
    if ratings:
        score, item = max(
            ratings.values(), key=lambda rating: (rating[0], -rating[1].pk)
        )
        favorites.append(
            _favorite(user, item, "Highest-rated title", f"{score:g} / 10")
        )
    return favorites


def generate_wrapped(user, year, *, preview=False):
    """Persist a recap. Once published, a snapshot is never replaced."""
    now = timezone.localtime()
    cutoff = publication_date(year)
    end = timezone.make_aware(datetime.combine(cutoff, time.min))
    if not preview and now < end:
        raise ValueError("The annual recap cannot be published before its cutoff.")
    if preview and now.year < year:
        raise ValueError("Cannot preview a future year.")
    existing = AnnualWrapped.objects.filter(
        user=user, year=year, is_preview=False
    ).first()
    if existing is not None:
        return existing

    summary = _build_summary(user, year, min(now, end) if preview else end)
    fields = {
        "period_end": min(now.date(), cutoff - timedelta(days=1)),
        "generated_at": now,
        "data": summary,
        "is_preview": preview,
    }
    wrapped, created = AnnualWrapped.objects.get_or_create(
        user=user, year=year, defaults=fields
    )
    if not created:
        AnnualWrapped.objects.filter(pk=wrapped.pk, is_preview=True).update(**fields)
        wrapped.refresh_from_db()
    return wrapped
