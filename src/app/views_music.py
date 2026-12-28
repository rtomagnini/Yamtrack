"""Lazy listening history and opt-in updates to saved recaps."""

from collections import Counter
from datetime import date, timedelta
from uuid import uuid4

from django.contrib import messages
from django.core import signing
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from app import music
from app.models import AnnualWrapped
from app.tasks import prepare_recap_review
from app.views_wrapped import render_recap
from app.wrapped import rebuild_end, recap_stop, recap_version, schedule_artwork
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
    end = recap_stop(recap)
    data = music.summary(request.user, music.midnight(date(year, 1, 1)), end, annual=True)
    if request.method == "POST" and data:
        try:
            preview = signing.loads(request.POST.get("preview", ""), salt="wrapped-music", max_age=1800)
        except signing.BadSignature:
            preview = None
        with transaction.atomic():
            current = get_object_or_404(AnnualWrapped.objects.select_for_update(), pk=recap.pk, user=request.user)
            if preview == [recap_version(current), data]:
                _replace(current, {**current.data, "music": data}, current.generated_at)
                return redirect("wrapped_year", year=year)
        messages.info(request, "Preview expired or listening history changed. Review the updated preview.")
        return redirect("wrapped_music", year=year)
    return render(request, "app/music_preview.html", {
        "backups": recap.backups.only("pk", "saved_at", "period_end").order_by("-pk"),
        "rebuild_end": rebuild_end(recap),
        "recap": recap, "music": data, "year": year,
        "preview": signing.dumps([recap_version(recap), data], salt="wrapped-music", compress=True),
    })


def _replace(recap, data, generated_at, period_end=None):
    """Call under a row lock so the backup and replacement commit together."""
    period_end = period_end or recap.period_end
    if recap.data == data and recap.generated_at == generated_at and recap.period_end == period_end:
        return
    if not recap.is_preview:
        recap.backups.create(data=recap.data, generated_at=recap.generated_at, period_end=recap.period_end)
    recap.data = data
    recap.generated_at = generated_at
    recap.period_end = period_end
    recap.reading_position = ""
    recap.save(update_fields=["data", "generated_at", "period_end", "reading_position"])
    schedule_artwork(recap)


def _review_key(recap, job):
    return f"wrapped-review:{recap.user_id}:{recap.pk}:{job}"


@require_POST
def rebuild(request, year):
    recap = get_object_or_404(AnnualWrapped, user=request.user, year=year, is_preview=False)
    job = uuid4()
    zone = timezone.get_current_timezone_name()
    pending = f"wrapped-pending:{recap.user_id}:{recap.pk}:{zone}"
    if not cache.add(pending, str(job), timeout=600):
        existing = cache.get(pending)
        if existing:
            return redirect("wrapped_review", year=year, job=existing)
    key = _review_key(recap, job)
    cache.set(key, "pending", timeout=600)
    prepare_recap_review.delay(recap.pk, key, zone, pending, str(job))
    return redirect("wrapped_review", year=year, job=job)


@never_cache
@require_http_methods(["GET", "POST"])
def review(request, year, job=None, backup_id=None):
    recap = get_object_or_404(AnnualWrapped, user=request.user, year=year)
    version = recap_version(recap)
    if backup_id is not None:
        backup = get_object_or_404(recap.backups, pk=backup_id)
        data, generated_at, period_end = backup.data, backup.generated_at, backup.period_end
    else:
        key = _review_key(recap, job)
        result = cache.get(key)
        if result == "pending":
            return render(request, "app/wrapped_pending.html", {"year": year})
        if not isinstance(result, dict) or result["version"] != version:
            messages.error(request, "Review failed, expired or out of date. Your Wrapped is unchanged.")
            return redirect("wrapped_music", year=year)
        data, generated_at = result["data"], result["generated_at"]
        period_end = result.get("period_end", recap.period_end)

    signer = signing.TimestampSigner(salt="wrapped-review")
    identity = f"{version}:{job}:{backup_id}:{period_end}"
    if request.method == "POST":
        try:
            verified = signer.unsign(request.POST.get("confirm", ""), max_age=1800)
        except signing.BadSignature:
            verified = None
        with transaction.atomic():
            current = get_object_or_404(AnnualWrapped.objects.select_for_update(), pk=recap.pk, user=request.user)
            if verified == identity and recap_version(current) == version:
                _replace(current, data, generated_at, period_end)
                messages.success(request, "Wrapped saved. You can restore the previous version from Import Data.")
                return redirect("wrapped_year", year=year)
        messages.error(request, "Review expired or outdated. Your Wrapped is unchanged.")
        return redirect("wrapped_music", year=year)

    previous = recap.data
    previous_end = recap.period_end
    recap.period_end = period_end
    recap.data = data
    return render_recap(request, recap, year, review={
        "restore": bool(backup_id), "confirm": signer.sign(identity),
        "previous": previous, "previous_end": previous_end, "generated_at": generated_at,
    })
