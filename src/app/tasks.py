"""Background tasks owned by the media app."""

from celery import shared_task
from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.db.models import Exists, OuterRef
from django.utils import timezone

from app.models import AnnualWrapped
from app.wrapped import generate_wrapped, publication_date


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
