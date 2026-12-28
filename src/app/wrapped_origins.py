"""Aggregate country, language and genre shares while generating a recap."""

from calendar import month_abbr
from collections import Counter, defaultdict
from math import sqrt
from time import monotonic

import requests
from django.conf import settings
from django.core.cache import cache

from app.helpers import minutes_to_hhmm
from app.models import Movie, Sources
from app.providers import services, tmdb
from app.series_identity import manual_shows, series_report


def _key(kind, source, media_id, reference, pk):
    raw = media_id if source == Sources.TMDB else reference
    if raw and str(raw).isascii() and str(raw).isdigit() and int(raw):
        return kind, str(int(raw))
    return kind, f"local-{pk}"


def _lookup(keys):
    """Reuse catalog results, then fill cache misses within a shared time budget."""
    names = {key: f"tmdb_{key[0]}_{key[1]}" for key in keys if key[1].isdigit()}
    prefix = f"wrapped:origins:{settings.TMDB_LANG}:"
    saved = cache.get_many([prefix + name for name in names.values()])
    missing = [name for name in names.values() if prefix + name not in saved]
    catalog = cache.get_many(missing) if missing else {}
    result = {}
    deadline = monotonic() + 60
    fetch = bool(settings.TMDB_API) and not settings.TESTING
    for key, name in names.items():
        data = saved.get(prefix + name)
        if data is None:
            data = (catalog.get(name) or {}).get("wrapped_metadata")
            if data is None and fetch and monotonic() < deadline:
                try:
                    response = services.session.get(
                        f"{tmdb.base_url}/{key[0]}/{key[1]}", params=tmdb.base_params, timeout=4,
                    )
                    if response.status_code == 404:
                        data = {}
                    else:
                        response.raise_for_status()
                        data = tmdb.wrapped_metadata(response.json())
                except (requests.RequestException, ValueError, TypeError, AttributeError):
                    # An unavailable provider must not prevent annual publication.
                    fetch = False
            if data is not None:
                cache.set(prefix + name, data, timeout=86400 * (180 if data else 1))
        if not data and (catalog.get(name) or {}).get("genres"):
            # Older catalog entries kept only the first country and sometimes
            # defaulted a missing language to English. Only genres are reliable.
            data = {"genres": catalog[name]["genres"]}
        if data:
            result[key] = data
    return result


def origins(user, start, watched):
    if not watched:
        return None
    references = {show.item_id: ref for ref, show in manual_shows(user)}

    def identify(kind, source, media_id, reference, pk):
        if kind == "tv":
            reference = reference or references.get(pk)
        return _key(kind, source, media_id, reference, pk)

    current = defaultdict(Counter)
    for (kind, item), months in watched.items():
        key = identify(kind, item.source, item.media_id, item.tmdb_id, item.pk)
        current[key].update(months)
    if not any(key[1].isdigit() for key in current):
        return None
    prior = set()
    for kind, source, path in (
        ("movie", Movie.objects.filter(user=user, end_date__lt=start), "item__"),
        ("tv", series_report(user).watches().filter(end_date__lt=start, item__isnull=False)
         .exclude(item__source=Sources.YOUTUBE), "related_season__related_tv__item__"),
    ):
        fields = [path + field for field in ("source", "media_id", "tmdb_id", "pk")]
        for row in source.order_by().values_list(*fields).distinct().iterator():
            prior.add(identify(kind, *row))
    ordered = sorted(current, key=lambda key: (-current[key].total(), key))
    metadata = _lookup(ordered + sorted(prior - current.keys()))
    return summarize(current, metadata, prior)


def summarize(current, metadata, prior):
    countries, languages, titles, minutes = Counter(), Counter(), Counter(), Counter()
    monthly = defaultdict(Counter)
    coverage = Counter()
    for key, months in current.items():
        info = metadata.get(key, {})
        codes = info.get("countries", [])
        if codes:
            coverage["countries"] += 1
            for code in codes:
                countries[code] += 1 / len(codes)
        if language := info.get("language"):
            languages[language] += 1
            coverage["languages"] += 1
        genres = info.get("genres", [])
        if genres:
            coverage["genres"] += 1
            for genre in genres:
                titles[genre] += 1 / len(genres)
                for month, value in months.items():
                    minutes[genre] += value / len(genres)
                    monthly[genre][month] += value / len(genres)
    if not coverage:
        return None

    def ranking(values):
        return sorted(values, key=lambda name: (-round(values[name], 8), name))

    def shares(values):
        return [{"code": key, "share": round(100 * values[key] / values.total(), 1)}
                for key in ranking(values)]

    def leaders(values, timed):
        return [{
            "name": name, "share": round(100 * values[name] / values.total(), 1),
            "value": minutes_to_hhmm(round(values[name])) if timed else f"{values[name]:.2f}".rstrip("0").rstrip("."),
        } for name in ranking(values)[:5]] if values.total() else []

    previous = [metadata.get(key, {}).get("genres") for key in prior]
    known = {genre for genres in previous if genres for genre in genres}
    discoveries = [name for name in ranking(titles) if name not in known] if previous and all(previous) else []
    peak = max((max(values.values()) for values in monthly.values()), default=0)
    bubbles = [{
        "name": name,
        "months": [{"name": month_abbr[i], "time": minutes_to_hhmm(round(monthly[name][i])),
                    "size": round(100 * sqrt(monthly[name][i] / peak), 2)} for i in range(1, 13)],
    } for name in ranking(minutes)[:5]] if peak else []
    return {
        "total": len(current), "coverage": dict(coverage), "countries": shares(countries),
        "languages": shares(languages)[:5], "titles": leaders(titles, False),
        "time": leaders(minutes, True), "discoveries": discoveries, "bubbles": bubbles,
    }
