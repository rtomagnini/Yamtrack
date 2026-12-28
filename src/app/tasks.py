"""Background tasks owned by the media app."""

from datetime import datetime, timedelta

from celery import shared_task
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.cache import cache
from django.db import OperationalError, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from requests.exceptions import RequestException

from app.models import AnnualWrapped, Episode, Item, MediaTypes, Sources, WrappedGeneration
from app.providers.youtube import video_categories, video_id_from_thumbnail
from app.wrapped_artwork import archive
from app.providers import services
from app.wrapped import build_recap, generate_wrapped, publication_date, recap_stop, recap_version


@shared_task(
    autoretry_for=(OperationalError, RequestException, services.ProviderAPIError),
    retry_backoff=30,
    max_retries=3,
    ignore_result=True,
)
def fill_home_episode_metadata(season_item_id):
    """Backfill incomplete episodes without changing watch or completion state."""
    from events.calendar import sync_watched_season

    season = Item.objects.filter(
        pk=season_item_id, source=Sources.TMDB.value, media_type=MediaTypes.SEASON.value,
    ).first()
    if season is None:
        return
    metadata = services.get_media_metadata(
        MediaTypes.SEASON.value, season.media_id, season.source, [season.season_number],
    )
    sync_watched_season(season, metadata["episodes"])


@shared_task(ignore_result=True)
def archive_wrapped_artwork(recap_id):
    recap = AnnualWrapped.objects.filter(pk=recap_id, is_preview=False).first()
    if recap:
        archive(recap)


@shared_task(name="Warm Wrapped YouTube categories", ignore_result=True)
def warm_wrapped_categories():
    if not settings.YOUTUBE_API_KEY:
        return
    today = timezone.localdate()
    start = timezone.make_aware(datetime(today.year - int(today.month == 1), 1, 1))
    rows = Episode.objects.filter(
        item__source=Sources.YOUTUBE, end_date__gte=start, end_date__lte=timezone.now(),
    ).order_by().values_list("item__youtube_video_id", "item__image").distinct()
    ids = {video_id or video_id_from_thumbnail(image) for video_id, image in rows.iterator()}
    ids.discard(None)
    video_categories(ids)


def _published(user_id, year):
    return AnnualWrapped.objects.filter(user_id=user_id, year=year, is_preview=False).exists()


def _failed(job, exc):
    # Provider exceptions may contain credentials or private URLs.
    job.state = WrappedGeneration.State.FAILED
    job.error = type(exc).__name__
    job.save(update_fields=["state", "error", "updated_at"])


def enqueue_wrapped(user_id, year):
    state = WrappedGeneration.State
    with transaction.atomic():
        if timezone.localdate() < publication_date(year) or _published(user_id, year):
            return False
        job, created = WrappedGeneration.objects.select_for_update().get_or_create(
            user_id=user_id, year=year, defaults={"state": state.QUEUED},
        )
        if not created:
            if job.state in (state.RUNNING, state.QUEUED) and job.updated_at > timezone.now() - timedelta(hours=2):
                return False
            job.state, job.error = state.QUEUED, ""
            job.save()
    try:
        generate_annual_wrapped.delay(user_id, year)
    except Exception as exc:
        _failed(job, exc)
        return False
    return True


@shared_task(
    name="Generate annual Wrapped",
    autoretry_for=(OperationalError,),
    retry_backoff=60,
)
def generate_annual_wrapped(user_id, year):
    """Publish one user's recap."""
    user = (
        get_user_model()
        .objects.filter(
            pk=user_id,
            is_active=True,
            is_demo=False,
        )
        .first()
    )
    if user is None:
        WrappedGeneration.objects.filter(user_id=user_id, year=year).delete()
        return
    state = WrappedGeneration.State
    with transaction.atomic():
        job, _ = WrappedGeneration.objects.select_for_update().get_or_create(
            user=user, year=year, defaults={"state": state.QUEUED},
        )
        if _published(user_id, year):
            job.state, job.error = state.READY, ""
            job.save()
            return
        if job.state == state.RUNNING and job.updated_at > timezone.now() - timedelta(hours=2):
            return
        job.state, job.error = state.RUNNING, ""
        job.save()
    try:
        generate_wrapped(user, year)
    except Exception as exc:
        _failed(job, exc)
        raise
    job.state = state.READY
    job.save()


@shared_task(name="Queue annual Wrapped")
def queue_annual_wrapped():
    """Catch up after an outage, while publishing each user's recap once."""
    today = timezone.localdate()
    year = today.year - 1
    published = AnnualWrapped.objects.filter(
        user_id=OuterRef("pk"),
        year=year,
        is_preview=False,
    )
    users = get_user_model().objects.filter(
        is_active=True,
        is_demo=False,
        date_joined__date__lt=publication_date(year),
    )
    users = users.filter(~Exists(published)).values_list("pk", flat=True)
    for user_id in users.iterator():
        enqueue_wrapped(user_id, year)


@shared_task(ignore_result=True)
def prepare_recap_review(recap_id, key, zone, pending, job):
    """Build a temporary review only. Publishing requires a separate user action."""
    try:
        recap = AnnualWrapped.objects.select_related("user").get(pk=recap_id, is_preview=False)
        version = recap_version(recap)
        with timezone.override(zone):
            data = build_recap(recap.user, recap.year, recap_stop(recap))
        cache.set(key, {
            "data": data, "version": version, "generated_at": timezone.now(),
        }, timeout=1800)
    except Exception:
        cache.set(key, "failed", timeout=1800)
        raise
    finally:
        if cache.get(pending) == job:
            cache.delete(pending)
