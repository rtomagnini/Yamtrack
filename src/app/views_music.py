"""Lazy listening history and opt-in updates to saved recaps."""

from collections import Counter
from datetime import date, timedelta

from django.contrib import messages
from django.core import signing
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from app import music
from app.models import AnnualWrapped
from app.wrapped import publication_date
from integrations.spotify import track_covers


@never_cache
@require_GET
def timeline(request):
    day = request.GET.get("day")
    try:
        if day:
            start = end = date.fromisoformat(day)
        elif request.GET.get("start"):
            start = date.fromisoformat(request.GET["start"])
            end = date.fromisoformat(request.GET.get("end", ""))
        else:
            start = end = None
        rows = music.listens(request.user, music.midnight(start) if start else None,
                             music.midnight(end + timedelta(days=1)) if end else None)
    except (ValueError, OverflowError) as exc:
        raise Http404 from exc
    entries = list(music.sessions(rows, detail=True))[::-1] if day else music.timeline_days(rows)
    page = Paginator(entries, 10).get_page(request.GET.get("page"))
    if day:
        tracks = [track for session in page for track in session.tracks]
        covers = track_covers(request.user, {track.uri for track in tracks})
        for track in tracks:
            track.cover = covers.get(track.uri)
            track.time = music.duration(track.duration_ms or track.ms_played)
            track.url = music.track_url(track.uri)
    else:
        counts = Counter(session.end.date() for session in music.session_history(request.user))
        for entry in page:
            entry["sessions"] = counts[entry["bucket"]]
            entry["time"] = music.duration(entry["ms"])
    params = request.GET.copy()
    if page.has_next():
        params["page"] = page.next_page_number()
    return render(request, "app/components/music_timeline.html", {
        "page": page, "day": day, "params": params.urlencode(),
    })


@never_cache
@require_http_methods(["GET", "POST"])
def wrapped_music(request, year):
    recap = get_object_or_404(AnnualWrapped, user=request.user, year=year)
    end = music.midnight(min(publication_date(year), recap.period_end + timedelta(days=1)))
    if recap.is_preview:
        end = min(end, recap.generated_at)
    data = music.summary(request.user, music.midnight(date(year, 1, 1)), end, annual=True)
    if request.method == "POST" and data:
        try:
            preview = signing.loads(request.POST.get("preview", ""), salt="wrapped-music", max_age=1800)
        except signing.BadSignature:
            preview = None
        with transaction.atomic():
            current = get_object_or_404(AnnualWrapped.objects.select_for_update(), pk=recap.pk, user=request.user)
            if preview == [current.pk, current.generated_at.isoformat(), data]:
                current.data["music"] = data
                current.save(update_fields=["data"])
                return redirect("wrapped_year", year=year)
        messages.info(request, "Preview expired or listening history changed. Review the updated preview.")
        return redirect("wrapped_music", year=year)
    return render(request, "app/music_preview.html", {
        "recap": recap, "music": data, "year": year,
        "preview": signing.dumps([recap.pk, recap.generated_at.isoformat(), data], salt="wrapped-music", compress=True),
    })
