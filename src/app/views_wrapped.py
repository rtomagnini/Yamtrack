from datetime import date

from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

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
    return render(
        request,
        "app/wrapped.html",
        {
            "recap": recap,
            "year": year,
            "period_start": date(year, 1, 1),
            "publication_date": release,
            "is_pending": today >= release,
            "archive": sorted(archive, reverse=True) if len(archive) > 1 else [],
        },
    )
