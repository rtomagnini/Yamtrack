"""Additional media stories calculated once when a Wrapped edition is built."""

from calendar import month_abbr
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models.functions import ExtractYear
from django.utils import timezone

from app.helpers import minutes_to_hhmm
from app.metadata import display_metadata
from app.models import Game, Season, Status, TV
from app.series_identity import series_report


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


def add_season(grouped, season, show, stamp, minutes):
    """Keep a single poster and tracker per linked season, not one per watch."""
    key = (show.item_id, season.item.season_number)
    if key not in grouped:
        grouped[key] = {
            "item": season.item, "show": show, "dates": [], "minutes": 0, "ids": set(),
        }
    row = grouped[key]
    row["dates"].append(stamp)
    row["minutes"] += minutes or 0
    row["ids"].add(season.pk)


def series_year(user, start, end, grouped, shows):
    if not grouped:
        return None
    report = series_report(user)
    prior = defaultdict(set)
    earlier = report.watches().filter(end_date__lt=start, item__isnull=False).exclude(
        item__source="youtube",
    ).exclude(related_season__item__season_number=0)
    for item, year in earlier.annotate(
        series_key=report.title("item_id"), watched_year=ExtractYear("end_date"),
    ).order_by().values_list("series_key", "watched_year").distinct():
        prior[item].add(year)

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

    def consider(label, title, dates, change):
        if not change or change[0] != Status.COMPLETED:
            return
        watches = {stamp for stamp in dates if stamp <= change[1]}
        if len(watches) < 2:
            return
        span = (timezone.localdate(max(watches)) - timezone.localdate(min(watches))).days + 1
        fastest[label] = min((span, title), fastest.get(label, (span, title)))

    for pk, dates in by_show.items():
        item_id = show_ids[pk]
        change = changes.get(pk)
        if change and change[0] == Status.DROPPED:
            dropped += 1
        if prior[item_id]:
            continue
        started += 1
        if change and change[0] == Status.COMPLETED and min(dates) <= change[1]:
            finished += 1
            consider("Fastest show", display_metadata(shows[item_id].item, user).title, dates, change)
    for key, row in grouped.items():
        if row["item"].season_number == 0 or key in prior_seasons:
            continue
        for pk in row["ids"]:
            consider("Fastest season", season_name(row), row["dates"], season_changes.get(pk))
    records = [
        _record(label, title, f"{days} day{'s' if days != 1 else ''}")
        for label, (days, title) in fastest.items()
    ]
    if by_show:
        key = max((show_ids[pk] for pk in by_show), key=lambda k: (len(prior[k]), -k))
        if prior[key]:
            records.append(_record("Most years watched", display_metadata(shows[key].item, user).title,
                                   f"{len(prior[key]) + 1} years"))
    return {"top": top, "started": started, "finished": finished, "dropped": dropped, "records": records}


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
            if missing:
                key = max(missing, key=lambda k: (len(old[k]), -k))
                item = TV.objects.select_related("item").get(user=user, item_id=key).item
                records.append(_record("Not watched this year", display_metadata(item, user).title,
                                       f"{len(old[key])} views in {previous_year.year}"))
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
