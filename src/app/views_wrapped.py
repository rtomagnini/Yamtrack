from datetime import date

from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from app.helpers import minutes_to_hhmm
from app.models import AnnualWrapped
from app.wrapped import featured_year, publication_date


def _share_card(data, year, total_time):
    """Expose just the content needed to draw the personal card in the browser."""
    favorites = data.get("favorites", [])[:3]
    if not favorites:
        favorites = [
            {
                "label": group["label"],
                "title": row["title"],
                "image": row.get("image"),
                "value": row.get("time") or f"{row.get('count', 0)} logged",
            }
            for group in data.get("counts", [])
            for row in group.get("top", [])[:1]
        ][:3]
    runs = (data.get("series") or {}).get("marathons", [])
    return {
        "year": year,
        "total": total_time,
        "has_music": bool(data.get("music")),
        "days": data.get("active_days", 0),
        "activities": data.get("activity_count", 0),
        "streak": data.get("longest_streak", 0),
        "favorites": [
            {key: item.get(key) or "" for key in ("label", "title", "image", "value")}
            for item in favorites
        ],
        "profile": (data.get("habits") or {}).get("name"),
        "marathon": runs[0]["title"] if runs else "",
        "episodes": runs[0]["count"] if runs else 0,
        "peak": data.get("peak_month", ""),
    }


def _chapters(data):
    """Keep rankings in one chapter, including on snapshots from older releases."""
    covers = []
    series_top = []
    library = []
    reading = []
    games = None
    for item in data.get("favorites", []):
        if item.get("image") and item["image"] not in covers:
            covers.append(item["image"])
    for group in data.get("counts", []):
        if group.get("reading_days"):
            reading.append(group)
        elif group.get("label") == "Play sessions" and data.get("gaming"):
            games = group
        elif not (group.get("label") == "Episodes watched" and data.get("series")):
            library.append(group)
        if group.get("label") == "Episodes watched":
            series_top = group.get("top", [])
        for item in group.get("top", []):
            if item.get("image") and item["image"] not in covers:
                covers.append(item["image"])
    return {
        "covers": covers[:3],
        "series_top": series_top,
        "library": library,
        "reading": reading,
        "games": games,
    }


@never_cache
@require_GET
def wrapped(request, year=None):
    """Render the signed-in user's saved recap or publication date."""
    today = timezone.localdate()
    featured = featured_year(today, request.user)
    year = featured if year is None else year
    recaps = AnnualWrapped.objects.filter(user=request.user).order_by("-year")
    recap = recaps.filter(year=year).first()
    if recap is None and year not in (featured, today.year):
        raise Http404
    archive = set(recaps.values_list("year", flat=True))
    archive.add(featured)
    return render_recap(request, recap, year, archive=archive)


def render_recap(request, recap, year, *, archive=None, review=None):
    """Show the same chapters for a saved recap and an uncommitted preview."""
    today = timezone.localdate()
    release = publication_date(year)
    archive = archive or set()
    archive.add(year)
    data = recap.data if recap else {}
    watch = data.get("estimated_minutes", 0)
    listening = data.get("music") or {}
    music_ms = listening.get("ms", listening.get("minutes", 0) * 60000)
    other_ms = (watch + data.get("recorded_minutes", 0)) * 60000
    total_ms = other_ms + music_ms
    total_time = minutes_to_hhmm(total_ms // 60000) if total_ms >= 60000 else listening.get("time", "")
    return render(
        request,
        "app/wrapped.html",
        {
            "recap": recap,
            "review": review,
            "data": data,
            "share_card": _share_card(data, year, total_time),
            **_chapters(data),
            "total_time": total_time,
            "watch_share": round(100 * watch * 60000 / total_ms, 2) if total_ms else 0,
            "other_share": round(100 * other_ms / total_ms, 2) if total_ms else 0,
            "year": year,
            "period_start": date(year, 1, 1),
            "publication_date": release,
            "days_to_release": (release - today).days,
            "previous_wrapped": max((y for y in archive if y < year), default=None),
            "is_pending": today >= release,
            "archive": sorted(archive, reverse=True) if len(archive) > 1 else [],
        },
    )
