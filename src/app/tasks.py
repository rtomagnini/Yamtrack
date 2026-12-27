"""Background tasks owned by the media app."""

from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import OperationalError
from django.db.models import Exists, OuterRef
from django.utils import timezone
from requests.exceptions import RequestException

from app.models import AnnualWrapped, Item, MediaTypes, Sources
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
    if user is not None:
        generate_wrapped(user, year)


@shared_task(name="Queue annual Wrapped")
def queue_annual_wrapped():
    """Catch up after an outage, while publishing each user's recap once."""
    today = timezone.localdate()
    year = today.year if today >= publication_date(today.year) else today.year - 1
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
        generate_annual_wrapped.delay(user_id, year)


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
