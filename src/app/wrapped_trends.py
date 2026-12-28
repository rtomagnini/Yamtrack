"""Additional media stories calculated once when a Wrapped edition is built."""

from calendar import month_abbr
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Min
from django.db.models.functions import ExtractYear
from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app.metadata import display_metadata
from app.models import Game, Item, MediaTypes, Season, Sources, Status, TV
from app.series_identity import series_report
from events.models import Event


def _record(label, title, value):
    return {"label": label, "title": title, "value": value}


def _transitions(model, ids, start, end):
    """Use status changes as dated evidence, ignoring edits to an unchanged status."""
    last = {}
    changes = {}
    history = model.history.filter(id__in=ids, history_date__lt=end)
    for key, status, stamp in history.order_by("id", "history_date", "history_id").values_list(
        "id", "status", "history_date",
    ).iterator():
        if status != last.get(key) and stamp >= start:
            changes[key] = (status, stamp)
        last[key] = status
    return changes


def add_season(grouped, season, show, stamp, minutes, episode_number):
    """Keep a single poster and tracker per linked season, not one per watch."""
    key = (show.item_id, season.item.season_number)
    if key not in grouped:
        grouped[key] = {
            "item": season.item, "show": show, "dates": [], "minutes": 0, "ids": set(), "first": {},
        }
    row = grouped[key]
    row["dates"].append(stamp)
    row["minutes"] += minutes or 0
    row["ids"].add(season.pk)
    if episode_number:
        first = row["first"]
        first[episode_number] = min(first.get(episode_number, stamp), stamp)


def _completion_catalog(report, candidates):
    """Collect expected episodes for potential records, including unwatched seasons."""
    catalog = defaultdict(lambda: defaultdict(dict))
    if not candidates:
        return catalog
    keys = {(item.source, item.media_id): pk for pk, item in candidates.items()}
    for primary, *others in report.groups:
        if primary.item_id in candidates:
            for other in others:
                keys[other.item.source, other.item.media_id] = primary.item_id
    seasons = Item.objects.filter(
        media_type=MediaTypes.SEASON, season_number__gt=0,
        media_id__in={key[1] for key in keys},
    ).order_by().values_list("pk", "source", "media_id", "season_number")
    manual = {}
    remote = {}
    for pk, source, media_id, number in seasons:
        key = keys.get((source, media_id))
        if key is None:
            continue
        episodes = catalog[key][number]
        if source == Sources.MANUAL:
            manual[media_id, number] = episodes
        else:
            remote[pk] = episodes
    # TMDB episode items alone can be just the subset the user watched.
    for item_id, number, day, stamp in Event.objects.filter(
        item_id__in=remote, content_number__gt=0,
    ).order_by().values_list("item_id", "content_number", "air_date", "datetime").iterator():
        remote[item_id][number] = day or (timezone.localdate(stamp) if stamp.year not in (1, 9999) else None)
    for media_id, season, number, day in Item.objects.filter(
        source=Sources.MANUAL, media_type=MediaTypes.EPISODE,
        media_id__in={key[0] for key in manual}, episode_number__gt=0,
    ).order_by().values_list("media_id", "season_number", "episode_number", "air_date").iterator():
        if (media_id, season) in manual:
            manual[media_id, season][number] = day
    return catalog


def series_year(user, start, end, grouped, shows):
    if not grouped:
        return None
    report = series_report(user)
    prior = defaultdict(set)
    earlier = report.watches().filter(end_date__lt=start, item__isnull=False).exclude(
        item__source="youtube",
    ).exclude(related_season__item__season_number=0)
    since = {}
    for item, year, first in earlier.annotate(
        series_key=report.title("item_id"), watched_year=ExtractYear("end_date"),
    ).order_by().values_list("series_key", "watched_year").annotate(first=Min("end_date")):
        prior[item].add(year)
        since[item] = min(first, since.get(item, first))

    by_show = defaultdict(list)
    for (_, number), row in grouped.items():
        if number != 0:
            by_show[row["show"].pk].extend(row["dates"])

    ordered = sorted(grouped.items(), key=lambda pair: (
        -len(pair[1]["dates"]), -pair[1]["minutes"], pair[0][0], pair[0][1] or 0,
    ))
    def name(row):
        return display_metadata(row["show"].item, user).title

    def season_name(row):
        number = row["item"].season_number
        return f"{name(row)} S{number}" if number is not None else name(row)

    top = [{
        "title": season_name(row), "image": display_metadata(row["item"], user).image,
        "count": len(row["dates"]), "time": minutes_to_hhmm(row["minutes"]) if row["minutes"] else "",
    } for _, row in ordered[:5]]
    show_ids = {row["show"].pk: row["show"].item_id for row in grouped.values()}
    changes = _transitions(TV, show_ids, start, end)
    season_changes = _transitions(Season, {pk for row in grouped.values() for pk in row["ids"]}, start, end)
    prior_seasons = set(earlier.annotate(series_key=report.title("item_id")).order_by().values_list(
        "series_key", "related_season__item__season_number",
    ).distinct())
    fastest = {}
    finished = dropped = started = 0
    candidates = {
        key[0]: row["show"].item for key, row in grouped.items()
        if changes.get(row["show"].pk, (None,))[0] == Status.COMPLETED
        or any(season_changes.get(pk, (None,))[0] == Status.COMPLETED for pk in row["ids"])
    }
    catalog = _completion_catalog(report, candidates)

    def consider(label, title, item_id, change, season_number=None):
        if not change or change[0] != Status.COMPLETED:
            return
        cutoff = timezone.localdate(change[1])
        watches = set()
        included = set()
        for number, episodes in catalog[item_id].items():
            if season_number is not None and number != season_number:
                continue
            if not episodes:
                return
            expected = {n for n, day in episodes.items() if not day or day <= cutoff}
            if not expected:
                continue
            included.add(number)
            first = grouped.get((item_id, number), {}).get("first", {})
            seen = {n for n, stamp in first.items() if stamp <= change[1]}
            if not expected <= seen or len(seen) != max(seen):
                return
            watches.update(first[n] for n in seen)
        if season_number is None and included and len(included) != max(included):
            return
        if len(watches) < 2:
            return
        span = (timezone.localdate(max(watches)) - timezone.localdate(min(watches))).days + 1
        fastest[label] = min((span, title), fastest.get(label, (span, title)))

    calendar = defaultdict(lambda: {"starts": [], "finishes": []})
    for pk, dates in by_show.items():
        item_id = show_ids[pk]
        change = changes.get(pk)
        title = display_metadata(shows[item_id].item, user).title
        if not prior[item_id]:
            calendar[timezone.localdate(min(dates)).month]["starts"].append(title)
        if change and change[0] == Status.COMPLETED and min(dates) <= change[1]:
            calendar[timezone.localdate(change[1]).month]["finishes"].append(title)
        if change and change[0] == Status.DROPPED:
            dropped += 1
        if prior[item_id]:
            continue
        started += 1
        if change and change[0] == Status.COMPLETED and min(dates) <= change[1]:
            finished += 1
            consider("Fastest show", display_metadata(shows[item_id].item, user).title, item_id, change)
    for key, row in grouped.items():
        if row["item"].season_number == 0 or key in prior_seasons:
            continue
        for pk in row["ids"]:
            consider("Fastest season", season_name(row), key[0], season_changes.get(pk), key[1])
    records = [
        _record(label, title, f"{days} day{'s' if days != 1 else ''}")
        for label, (days, title) in fastest.items()
    ]
    if by_show:
        key = max((show_ids[pk] for pk in by_show), key=lambda k: (len(prior[k]), -k))
        if prior[key]:
            records.append(_record("Most years watched", display_metadata(shows[key].item, user).title,
                                   f"{len(prior[key]) + 1} years"))
    returning = since.keys() & {show_ids[pk] for pk in by_show}
    if returning:
        oldest = min(returning, key=lambda k: (since[k], k))
        records.append(_record("Longest following", display_metadata(shows[oldest].item, user).title,
                               timezone.localdate(since[oldest]).strftime("Since %b %d, %Y")))
    return {"top": top, "started": started, "finished": finished, "dropped": dropped, "records": records,
            "calendar": [{"month": month_abbr[m], **calendar[m]} for m in sorted(calendar)]}


def channel_year(user, start, end, channels, dates):
    leaders = sorted(channels, key=lambda k: (-channels[k].count, -channels[k].minutes, k))[:5]
    views = sum(row.count for row in channels.values())
    monthly = []
    for key in leaders:
        counts = Counter(day.month for day in dates[key])
        item = display_metadata(channels[key].item, user)
        monthly.append({
            "title": item.title, "image": item.image, "count": channels[key].count,
            "months": [{"name": month_abbr[i], "count": counts[i]} for i in range(1, 13)],
        })
    peak = max(month["count"] for row in monthly for month in row["months"])
    for row in monthly:
        for month in row["months"]:
            month["height"] = round(month["count"] * 100 / peak, 2)
    records = []
    longest = 0
    for key in sorted(dates):
        previous = None
        run = 0
        for day in sorted(set(dates[key])):
            run = run + 1 if previous and day - previous == timedelta(days=1) else 1
            if run > longest:
                longest, winner = run, key
            previous = day
    if longest > 1:
        records.append(_record("Channel streak", display_metadata(channels[winner].item, user).title,
                               f"{longest} days in a row"))
    previous_year = start.replace(year=start.year - 1)
    if end >= start.replace(year=start.year + 1):
        old = defaultdict(list)
        rows = series_report(user).watches().filter(
            item__source="youtube", end_date__gte=previous_year, end_date__lt=start,
        ).values_list("related_season__related_tv__item_id", "end_date")
        for key, stamp in rows.iterator():
            if key is not None:
                old[key].append(timezone.localdate(stamp))
        def covered(mapping):
            months = {day.month for values in mapping.values() for day in values}
            return 1 in months and 12 in months
        if covered(old) and covered(dates):
            gains = {key: len(dates[key]) - len(old[key]) for key in old.keys() & dates.keys()}
            if gains and max(gains.values()) > 0:
                key = max(gains, key=lambda k: (gains[k], -k))
                records.append(_record("Largest gain", display_metadata(channels[key].item, user).title,
                                       f"+{gains[key]} view{'s' if gains[key] != 1 else ''} vs {previous_year.year}"))
            missing = [k for k in old.keys() - dates.keys() if len({d.month for d in old[k]}) >= 3]
            missing = sorted(missing, key=lambda k: (-len(old[k]), k))[:3]
            items = Item.objects.in_bulk(missing)
            for key in missing:
                item = items[key]
                records.append(_record("Not watched this year", display_metadata(item, user).title,
                                       f"{len(old[key])} views in {previous_year.year}"))
    active_months = {key: len({day.month for day in days}) for key, days in dates.items()}
    regular = max(active_months, key=lambda key: (
        active_months[key], len(set(dates[key])), channels[key].minutes, -key,
    ))
    if active_months[regular] >= 3:
        records.append(_record("Most consistent", display_metadata(channels[regular].item, user).title,
                               f"{active_months[regular]} active months"))
    return {"share": round(100 * sum(row["count"] for row in monthly) / views, 1),
            "leaders": monthly, "records": records}


def game_year(user, start, end, games, sessions):
    favorite = max(games, key=lambda k: (games[k].minutes, games[k].count, -k))
    platforms = Counter()
    names = {}
    progress = {}
    samples = []
    for stamp, pk, item, minutes, platform, percent in sorted(sessions):
        key = platform.casefold()
        names.setdefault(key, platform or "Unspecified")
        platforms[key] += minutes
        if item == favorite and percent is not None:
            progress[timezone.localdate(stamp).month] = percent
            samples.append(percent)
    rows = [{"name": names[key], "time": minutes_to_hhmm(minutes)}
            for key, minutes in platforms.most_common()] if any(platforms) else []
    points = [{"name": month_abbr[m], "value": value} for m, value in progress.items()]
    monthly = len(points) > 1
    if not monthly and len(samples) > 1:
        indices = sorted({round(i * (len(samples) - 1) / 11) for i in range(12)})
        points = [{"name": f"#{i + 1}", "value": samples[i]} for i in indices]
    completed = Game.objects.filter(
        user=user, item_id__in=games, start_date__gte=start, end_date__lt=end, status=Status.COMPLETED,
    ).select_related("item")
    finishes = [(game.end_date - game.start_date, game.pk, game.item)
                for game in completed if game.end_date - game.start_date >= timedelta(minutes=1)]
    record = None
    if finishes:
        elapsed, _, item = min(finishes)
        record = _record("Fastest finish", display_metadata(item, user).title,
                         minutes_to_hhmm(int(elapsed.total_seconds() // 60)) + " elapsed")
    return {"title": display_metadata(games[favorite].item, user).title,
            "monthly": monthly, "points": points if len(set(samples)) > 1 else [],
            "platforms": rows, "finish": record}
