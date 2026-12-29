"""Build annual recaps ahead of time and persist them for instant display."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app import music, wrapped_records, wrapped_trends
from app.metadata import display_metadata, runtime_expression
from app.models import (
    AnnualWrapped,
    BookSession,
    ComicSession,
    Episode,
    GameSession,
    Item,
    MangaSession,
    Movie,
)
from app.providers.youtube import video_categories, video_id_from_thumbnail
from app.series_identity import report_scope, series_report
from app.statistics import get_consumption_querysets
from app.wrapped_comparison import annual_comparison, time_highlights, time_kind
from app.wrapped_eras import QuarterlyActivity
from app.wrapped_habits import activity_records, build_habits, streak_calendar
from app.wrapped_personality import personality
from app.wrapped_origins import origins
from app.wrapped_media import MediaStories
from app.wrapped_obsessions import Peaks
from app.wrapped_revisits import Revisits
from app.wrapped_series import Screening, series_stories


def publication_date(year):
    """Return the date when the year's recap can be published."""
    return date(year + 1, 1, 1)


def featured_year(today, user):
    """Keep the just-ended year front and center during its release month."""
    if today.month == 1 and timezone.localdate(user.date_joined) < date(today.year, 1, 1):
        return today.year - 1
    return today.year


def recap_version(recap):
    """Include music-only edits that leave the original generation date intact."""
    revision = recap.backups.order_by("-pk").values_list("pk", flat=True).first()
    content = [recap.pk, revision, recap.generated_at.isoformat(), recap.period_end.isoformat(),
               recap.is_preview, recap.data]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def recap_stop(recap):
    end = music.midnight(min(publication_date(recap.year), recap.period_end + timedelta(days=1)))
    return min(end, recap.generated_at) if recap.is_preview else end


def rebuild_end(recap):
    """Only expand coverage after the full calendar year has elapsed."""
    release = publication_date(recap.year)
    if timezone.localdate() >= release:
        return release - timedelta(days=1)
    return recap.period_end


def _favorite(user, item, label, value):
    effective = display_metadata(item, user)
    return {
        "label": label,
        "title": effective.title,
        "image": effective.image,
        "background": getattr(effective, "backdrop_url", None),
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
            yield event, model, getattr(event, date_field)


@dataclass
class _TitleActivity:
    item: Item
    count: int = 0
    minutes: int = 0

    def add(self, count, minutes):
        self.count += count
        self.minutes += minutes or 0


def _record(titles, key, item, count, minutes):
    if key not in titles:
        titles[key] = _TitleActivity(item)
    titles[key].add(count, minutes)


def _ranked_group(user, label, titles, *, by_time=False):
    def ranking(activity):
        primary = (
            (activity.minutes, activity.count)
            if by_time
            else (activity.count, activity.minutes)
        )
        return (*primary, -activity.item.pk)

    ordered = sorted(titles.values(), key=ranking, reverse=True)
    minutes = sum(activity.minutes for activity in ordered)
    return {
        "label": label,
        "count": sum(activity.count for activity in ordered),
        "distinct": len(ordered),
        "minutes": minutes,
        "time": minutes_to_hhmm(minutes) if minutes else "",
        "top": [_ranked_title(user, activity) for activity in ordered[:5]],
    }


def _ranked_title(user, activity):
    item = display_metadata(activity.item, user)
    return {
        "title": item.title,
        "image": item.image,
        "count": activity.count,
        "time": minutes_to_hhmm(activity.minutes) if activity.minutes else "",
    }


def youtube_categories_by_time(groups):
    """Apply the same metric to saved and new editions without changing the snapshot."""
    minutes = sum(group.get("minutes", 0) for group in groups)
    metric = "minutes" if minutes else "count"
    total = minutes or sum(group["count"] for group in groups)
    ranked = [
        {**group, "by_time": bool(minutes),
         "share": round(100 * group.get(metric, 0) / total, 1) if total else 0}
        for group in groups
    ]
    return sorted(ranked, key=lambda group: (
        -group.get("minutes", 0), -group["count"], group["label"].casefold(),
    ))


def _youtube_breakdown(user, video_channels):
    categories = video_categories({key for key, _ in video_channels if isinstance(key, str)})
    grouped = defaultdict(dict)
    distinct = defaultdict(set)
    for (key, channel_id), activity in video_channels.items():
        name = categories.get(key)
        distinct[name].add(key)
        _record(grouped[name], channel_id, activity.item, activity.count, activity.minutes)

    def category(name):
        result = _ranked_group(user, name or "Uncategorized", grouped[name], by_time=True)
        result["distinct"] = len(distinct[name])
        result["ranking"] = "channel_time"
        return result

    return youtube_categories_by_time([category(name) for name in grouped])


@report_scope()
def _build_summary(user, year, end, listening_sessions, quarters):
    reading_types = {
        ComicSession: ("comic", "Comic issues read", "issue"),
        MangaSession: ("manga", "Manga chapters read", "chapter"),
        BookSession: ("book", "Book reading sessions", "session"),
    }
    activity_titles = defaultdict(dict)
    channels = {}
    video_channels = {}
    channel_dates = defaultdict(list)
    timed_views = 0
    seasons = {}
    game_sessions = []
    stories = MediaStories(
        user, timezone.make_aware(datetime.combine(date(year, 1, 1), time.min))
    )
    revisits = Revisits(user, stories.start)
    rankings = {"series": Counter(), "channel": Counter(), "game": Counter()}
    ranking_items = {}
    peaks = {kind: Peaks() for kind in ("tv", "game", "youtube")}
    ratings = {}
    days = Counter()
    month_counts = defaultdict(Counter)
    month_minutes = defaultdict(Counter)
    daily_time = defaultdict(Counter)
    categories = {"tv": "TV", "youtube": "YouTube", "movie": "Movies", "game": "Games"}
    comparison_totals = Counter()
    timestamps = Counter()
    daily_formats = defaultdict(set)
    moments = defaultdict(list)
    reading_minutes = Counter()
    longest_read = None
    tracked = defaultdict(set)
    title_counts = Counter()
    watched = defaultdict(Counter)
    screenings = []
    estimated = recorded = 0

    for event, model, stamp in _activity(user, year, end):
        day = timezone.localdate(stamp)
        timestamps[stamp.replace(microsecond=0)] += 1
        days[day] += 1
        is_youtube = model is Episode and event.item.source == "youtube"
        if model in (Episode, Movie):
            minutes = event.wrapped_runtime
            estimated += minutes or 0
        else:
            minutes = event.minutes
            recorded += minutes
        if model is Episode:
            label = "YouTube videos watched" if is_youtube else "Episodes watched"
            group = "channel" if is_youtube else "series"
            media = event.related_season.related_tv or event.related_season
            media = series_report(user).aliases.get(event.related_season.related_tv_id, media)
            rankings[group][media.item_id] += 1
            ranking_items[media.item_id] = media.item
            if is_youtube:
                timed_views += int(bool(minutes))
                channel_dates[media.item_id].append(day)
                stories.video(day, event.item, minutes)
                _record(channels, media.item_id, media.item, 1, minutes)
            else:
                wrapped_trends.add_season(
                    seasons, event.related_season, media, stamp, minutes, event.item.episode_number,
                )
                screenings.append(
                    Screening(
                        event.end_date,
                        media.item_id,
                        minutes,
                        event.related_season.item.season_number,
                        event.item.episode_number,
                    )
                )
        elif model is Movie:
            screenings.append(Screening(event.end_date))
            stories.movie(day, event.item, minutes)
            label = "Movies watched"
            media = event
        elif model is GameSession:
            label = "Play sessions"
            media = event.game
            stories.play(day, media.item_id, minutes)
            game_sessions.append((stamp, event.pk, media.item_id, minutes, event.platform, event.percentage_progress))
            rankings["game"][media.item_id] += event.minutes
            ranking_items[media.item_id] = media.item
        else:
            relation, label, _ = reading_types[model]
            stories.reading_days[label].add(day)
            media = getattr(event, relation)

        daily_formats[day].add(label)
        kind = time_kind(model, is_youtube)
        quarters.add(day, kind, media.item, minutes)
        if kind in peaks:
            peaks[kind].add(media.item_id, day, minutes if kind == "game" else 1)
        daily_time[day][kind] += (minutes or 0) * 60000
        # A reading session is one activity, regardless of the number of issues.
        month_counts[day.month][kind] += 1
        month_minutes[day.month][kind] += minutes or 0
        count = event.issues_read if model is ComicSession else 1
        comparison_totals["youtube" if is_youtube else model] += (
            minutes if model is GameSession else count
        )
        title = event.item if is_youtube else media.item
        if kind in ("tv", "movie"):
            watched[kind, title][day.month] += minutes or 0
        category = categories.get(kind) or label.split()[0]
        display = display_metadata(title, user)
        title_counts[kind, media.item_id] += 1
        if kind not in ("youtube", "movie"):
            tracked[type(media)].add(media.pk)
        if model in reading_types and minutes:
            reading_minutes[day.month] += minutes
            candidate = (minutes, -stamp.timestamp(), -event.pk, display.title)
            if longest_read is None or candidate > longest_read:
                longest_read = candidate
        name = display.title
        if kind == "tv" and screenings[-1].code:
            name = f"{name} · {screenings[-1].code}"
        moments[day].append((stamp, category, name, display.image, (minutes or 0) * 60000))
        key = title.pk
        if is_youtube:
            key = title.youtube_video_id or video_id_from_thumbnail(title.image) or key
            _record(video_channels, (key, media.item_id), media.item, count, minutes)
        _record(activity_titles[label], key, title, count, minutes)
        revisits.add(event, "youtube" if is_youtube else model, stamp, title, key)
        if media.score is not None:
            previous = ratings.get(media.item_id)
            if previous is None or media.score > previous[0]:
                ratings[media.item_id] = media.score, media.item

    for session in listening_sessions:
        day = session.end.date()
        days[day] += 1
        daily_formats[day].add("Music")
        daily_time[day]["music"] += session.ms
        tracks = f"{session.plays} play{'s' if session.plays != 1 else ''}"
        moments[day].append((session.start, "Music", tracks, "", session.ms))
        month_counts[day.month]["music"] += 1
        timestamps[session.start.replace(microsecond=0)] += 1
        comparison_totals["music"] += 1

    monthly = Counter({month: counts.total() for month, counts in month_counts.items()})
    peak_month = (
        max(monthly, key=lambda month: (monthly[month], -month)) if monthly else None
    )
    peak_value = monthly[peak_month] if peak_month else 0
    peak_day = min(days, key=lambda day: (-days[day], day), default=None)
    calendar = streak_calendar(days, end)
    longest_streak = calendar["length"] if calendar else 0
    counts = [
        _ranked_group(user, label, titles, by_time=label == "Play sessions")
        for label, titles in sorted(activity_titles.items())
    ]
    videos = activity_titles["YouTube videos watched"]
    channel_story = None
    if channels:
        timed_channels = {key: row for key, row in channels.items() if row.minutes}
        channel_story = {
            "timed_views": timed_views,
            "views": sum(row.count for row in channels.values()),
            "trend": wrapped_trends.channel_year(user, stories.start, end, channels, channel_dates),
            "by_views": _ranked_group(user, "Channels", channels)["top"],
            "by_time": _ranked_group(user, "Channels", timed_channels, by_time=True)[
                "top"
            ],
            "records": stories.youtube_records(channels, videos),
        }
    reading_units = {label: unit for _, label, unit in reading_types.values()}
    for group in counts:
        if group["label"] in stories.reading_days:
            group["unit"] = reading_units[group["label"]]
            group["reading_days"] = len(stories.reading_days[group["label"]])
    youtube_categories = _youtube_breakdown(user, video_channels)
    shows = activity_titles["Episodes watched"]
    timed = {key: title for key, title in shows.items() if title.minutes}
    by_time = _ranked_group(user, "Series", timed, by_time=True)["top"]
    series = series_stories(user, shows, screenings, by_time)
    if series:
        series["seasons"] = wrapped_trends.series_year(user, stories.start, end, seasons, shows)
    games = activity_titles.get("Play sessions")
    gaming = stories.gaming(games)
    if gaming:
        trend = wrapped_trends.game_year(user, stories.start, end, games, game_sessions)
        if finish := trend.pop("finish"):
            gaming["records"].append(finish)
        gaming["trend"] = trend
    bests = None
    if days:
        runs = series.get("marathons", [])
        current = wrapped_records.measures(
            days, longest_streak, runs[0]["count"] if runs else 0,
            stories.longest_play[0] if stories.longest_play else 0,
        )
        current["covered"] &= end >= music.midnight(publication_date(year))
        bests = wrapped_records.personal_bests(
            year, current, wrapped_records.previous_years(user, stories.start),
        )
    reading_dates = set().union(*stories.reading_days.values())
    reading_records = []
    if longest_read:
        month = min(reading_minutes, key=lambda m: (-reading_minutes[m], m))
        reading_records.extend([
            {"label": "Longest session", "title": longest_read[3], "value": minutes_to_hhmm(longest_read[0])},
            {"label": "Most reading time", "title": date(year, month, 1).strftime("%B"),
             "value": minutes_to_hhmm(reading_minutes[month])},
        ])
    if reading_dates:
        if not reading_minutes:
            active = Counter(day.month for day in reading_dates)
            month = min(active, key=lambda m: (-active[m], m))
            reading_records.append({
                "label": "Most reading days", "title": date(year, month, 1).strftime("%B"),
                "value": f"{active[month]} day" + ("s" if active[month] != 1 else ""),
            })
        streak = streak_calendar(dict.fromkeys(reading_dates, 1), end)
        if streak["length"] > 1:
            reading_records.append({"label": "Reading streak", "title": f'{streak["length"]} days',
                                    "value": f'{streak["start"]} – {streak["end"]}'})
    for group in counts:
        if group.get("unit") in ("chapter", "issue") and group["top"]:
            first = group["top"][0]
            unit = group["unit"]
            reading_records.append({
                "label": "Most manga chapters" if unit == "chapter" else "Most comic issues",
                "title": first["title"], "value": f'{first["count"]} {unit}' + ("s" if first["count"] != 1 else ""),
            })
    obsessions = []
    for kind, periods in peaks.items():
        if peak := periods.best(kind):
            key, row = peak
            item = display_metadata(ranking_items[key], user)
            obsessions.append({**row, "title": item.title, "image": item.image})
    summary = {
        "obsessions": obsessions,
        "discoveries": _discoveries(user, stories.start, rankings, ranking_items, channels),
        "origins": origins(user, stories.start, watched),
        "personal_bests": bests,
        "spotlight": wrapped_records.busiest_day(peak_day, moments[peak_day]) if peak_day else None,
        "perfect_day": wrapped_records.perfect_day(user, moments, peak_day, listening_sessions),
        "series": series,
        "cinema": stories.cinema(activity_titles.get("Movies watched"), ratings),
        "milestones": revisits.milestones(),
        "revisits": revisits.summary(),
        "channels": channel_story,
        "gaming": gaming,
        "reading_days": len(reading_dates),
        "reading_records": reading_records,
        "comparison": annual_comparison(user, end, comparison_totals, len(days), daily_time, rankings=rankings),
        "time_highlights": time_highlights(daily_time, end),
        "habits": build_habits(
            timestamps, longest_streak, len(series.get("marathons", []))
        ),
        "records": activity_records(days, daily_formats),
        "activity_count": sum(days.values()),
        "active_days": len(days),
        "peak_day": peak_day.strftime("%B %d").replace(" 0", " ") if peak_day else "",
        "peak_day_count": days[peak_day] if peak_day else 0,
        "longest_streak": longest_streak,
        "streak_calendar": calendar,
        "counts": counts,
        "youtube_categories": youtube_categories,
        "youtube_distinct": len(videos),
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
                "activities": dict(month_counts[month]),
                "minutes": dict(month_minutes[month]),
                "height": round(100 * monthly[month] / peak_value) if peak_value else 0,
            }
            for month in range(1, 13)
        ],
    }
    summary["personality"] = personality(summary, title_counts, tracked, stories.start, end)
    return summary


def _discoveries(user, start, rankings, items, channels):
    """Compare distinct annual picks against all earlier activity, not library additions."""
    known = set()
    if rankings["series"] or channels:
        earlier = Episode.objects.filter(
            related_season__user=user, item__isnull=False, end_date__lt=start,
        ).order_by().annotate(show_key=series_report(user).title("item_id"))
        for show, season in earlier.values_list("show_key", "related_season__item_id").distinct().iterator():
            known.add(show or season)
    if rankings["game"]:
        known.update(GameSession.objects.filter(
            game__user=user, session_date__lt=start,
        ).order_by().values_list("game__item_id", flat=True).distinct().iterator())

    groups = []
    for kind, label, ranking in (
        ("tv", "TV shows", rankings["series"]),
        ("youtube", "YouTube channels", rankings["channel"]),
        ("game", "Games", rankings["game"]),
    ):
        if not ranking:
            continue
        fresh = ranking.keys() - known
        group = {"kind": kind, "label": label, "total": len(ranking), "new": len(fresh)}
        if fresh:
            winner = max(fresh, key=lambda k: (
                channels[k].minutes if kind == "youtube" else 0, ranking[k], -k,
            ))
            pick = display_metadata(items[winner], user)
            group.update(title=pick.title, image=pick.image)
        groups.append(group)
    return groups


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
            if unit and count == 1:
                unit = unit.removesuffix("s")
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


def build_recap(user, year, stop):
    """Calculate all chapters without publishing or changing a saved recap."""
    start = music.midnight(date(year, 1, 1))
    listening_sessions = list(music.sessions(music.listens(user, start, stop)))
    quarters = QuarterlyActivity()
    summary = _build_summary(user, year, stop, listening_sessions, quarters)
    listening = music.summary(user, start, stop, annual=True, listening_sessions=listening_sessions)
    summary["eras"] = quarters.summary(user, summary["months"], listening)
    if listening:
        listening.pop("quarter_artists", None)
        if peak := (listening.get("moments") or {}).pop("artist_peak", None):
            summary["obsessions"].append(peak)
        summary["music"] = listening
    return summary


def schedule_artwork(recap):
    if not recap.is_preview:
        from app.tasks import archive_wrapped_artwork
        transaction.on_commit(lambda: archive_wrapped_artwork.delay(recap.pk), robust=True)


def generate_wrapped(user, year, *, preview=False, spotify_incomplete=False):
    """Scheduled generation never replaces a published snapshot."""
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

    data = build_recap(user, year, min(now, end))
    if spotify_incomplete:
        data["spotify_incomplete"] = True
    fields = {
        "period_end": min(now.date(), cutoff - timedelta(days=1)),
        "generated_at": now,
        "data": data,
        "is_preview": preview,
    }
    wrapped, created = AnnualWrapped.objects.get_or_create(
        user=user, year=year, defaults=fields
    )
    if not created:
        AnnualWrapped.objects.filter(pk=wrapped.pk, is_preview=True).update(**fields)
        wrapped.refresh_from_db()
    schedule_artwork(wrapped)
    return wrapped
