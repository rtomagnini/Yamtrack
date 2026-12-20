from datetime import date

from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from app.helpers import minutes_to_hhmm
from app.models import AnnualWrapped
from app.wrapped import publication_date


@never_cache
@require_GET
def wrapped(request, year=None):
    """Render the signed-in user's saved recap or publication date."""
    today = timezone.localdate()
    year = today.year if year is None else year
    recaps = AnnualWrapped.objects.filter(user=request.user).order_by("-year")
    recap = recaps.filter(year=year).first()
    if recap is None and year != today.year:
        raise Http404
    release = publication_date(year)
    archive = set(recaps.values_list("year", flat=True))
    archive.add(today.year)
    data = recap.data if recap else {}
    watch = data.get("estimated_minutes", 0)
    total = watch + data.get("recorded_minutes", 0)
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
        else:
            library.append(group)
        if group.get("label") == "Episodes watched":
            series_top = group.get("top", [])
        for item in group.get("top", []):
            if item.get("image") and item["image"] not in covers:
                covers.append(item["image"])
    return render(
        request,
        "app/wrapped.html",
        {
            "recap": recap,
            "data": data,
            "covers": covers[:3],
            "series_top": series_top,
            "library": library,
            "reading": reading,
            "games": games,
            "total_time": minutes_to_hhmm(total) if total else "",
            "watch_share": round(100 * watch / total) if total else 0,
            "year": year,
            "period_start": date(year, 1, 1),
            "publication_date": release,
            "is_pending": today >= release,
            "archive": sorted(archive, reverse=True) if len(archive) > 1 else [],
        },
    )
