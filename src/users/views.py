import logging
import uuid
from datetime import timedelta

import apprise
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_celery_beat.models import PeriodicTask

from app.models import AnnualWrapped, Item, MediaTypes
from app.music import TRACK_TIME, UNKNOWN_LENGTH, listens
from app.series_identity import BLOCKED, manual_shows
from integrations import plex_sync as plex_backfill
from integrations import spotify
from integrations.plex_library import PlexError
from integrations.models import PlexImportSettings
from users.forms import NotificationSettingsForm, PasswordChangeForm, ProfilePhotoForm, UserUpdateForm
from users.models import ProfilePhoto

logger = logging.getLogger(__name__)


@require_GET
def profile_photo(request, version):
    photo = get_object_or_404(ProfilePhoto, user=request.user, version=version)
    return HttpResponse(
        bytes(photo.jpeg), content_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@require_http_methods(["GET", "POST"])
def account(request):
    """Update the user's account and import/export data."""
    user_form = UserUpdateForm(instance=request.user)
    password_form = PasswordChangeForm(user=request.user)
    photo_form = ProfilePhotoForm()

    if request.method == "POST":
        if "photo_action" in request.POST:
            if request.user.is_demo:
                messages.error(request, "Profile photos are disabled for demo accounts.")
                return redirect("account")
            if request.POST["photo_action"] == "remove":
                ProfilePhoto.objects.filter(user=request.user).delete()
                messages.success(request, "Profile photo removed.")
                return redirect("account")
            photo_form = ProfilePhotoForm(request.POST, request.FILES)
            if photo_form.is_valid():
                ProfilePhoto.objects.update_or_create(
                    user=request.user,
                    defaults={"jpeg": photo_form.cleaned_data["photo"], "version": uuid.uuid4()},
                )
                messages.success(request, "Profile photo updated.")
                return redirect("account")
        elif "username" in request.POST:
            user_form = UserUpdateForm(request.POST, instance=request.user)

            if user_form.is_valid():
                user_form.save()
                messages.success(request, "Your username has been updated!")
                logger.info(
                    "Successful username change for user: %s",
                    request.user.username,
                )
                return redirect("account")
            logger.warning(
                "Failed username change for user: %s - %s",
                request.user.username,
                list(user_form.errors.keys()),
            )

        # Handle password update
        elif any(
            key in request.POST
            for key in ["old_password", "new_password1", "new_password2"]
        ):
            password_form = PasswordChangeForm(user=request.user, data=request.POST)

            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(
                    request,
                    user,
                )
                messages.success(request, "Your password has been updated!")
                logger.info(
                    "Successful password change for user: %s",
                    request.user.username,
                )
                return redirect("account")
            logger.warning(
                "Failed password change for user: %s - %s",
                request.user.username,
                list(password_form.errors.keys()),
            )

    context = {
        "user_form": user_form,
        "photo_form": photo_form,
        "password_form": password_form,
    }

    return render(request, "users/account.html", context)


@require_http_methods(["GET", "POST"])
def notifications(request):
    """Render the notifications settings page."""
    if request.method == "POST":
        form = NotificationSettingsForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Notification settings updated successfully!")
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, f"{error}")

        return redirect("notifications")

    form = NotificationSettingsForm(instance=request.user)

    return render(
        request,
        "users/notifications.html",
        {
            "form": form,
        },
    )


@require_GET
def search_items(request):
    """Search for items to exclude from notifications."""
    query = request.GET.get("q", "").strip()

    if not query or len(query) <= 1:
        return render(
            request,
            "users/components/search_results.html",
        )

    # Search for items that match the query
    items = (
        Item.objects.filter(
            Q(title__icontains=query),
        )
        .exclude(
            id__in=request.user.notification_excluded_items.values_list(
                "id",
                flat=True,
            ),
        )
        .distinct()[:10]
    )

    return render(
        request,
        "users/components/search_results.html",
        {"items": items, "query": query},
    )


@require_POST
def exclude_item(request):
    """Exclude an item from notifications."""
    item_id = request.POST["item_id"]
    item = get_object_or_404(Item, id=item_id)
    request.user.notification_excluded_items.add(item)

    # Return the updated excluded items list
    excluded_items = request.user.notification_excluded_items.all()

    return render(
        request,
        "users/components/excluded_items.html",
        {"excluded_items": excluded_items},
    )


@require_POST
def include_item(request):
    """Remove an item from the exclusion list."""
    item_id = request.POST["item_id"]
    item = get_object_or_404(Item, id=item_id)
    request.user.notification_excluded_items.remove(item)

    # Return the updated excluded items list
    excluded_items = request.user.notification_excluded_items.all()

    return render(
        request,
        "users/components/excluded_items.html",
        {"excluded_items": excluded_items},
    )


@require_GET
def test_notification(request):
    """Send a test notification to the user."""
    try:
        # Create Apprise instance
        apobj = apprise.Apprise()

        # Add all notification URLs
        notification_urls = [
            url.strip()
            for url in request.user.notification_urls.splitlines()
            if url.strip()
        ]
        if not notification_urls:
            messages.error(request, "No notification URLs configured.")
            return redirect("notifications")

        for url in notification_urls:
            apobj.add(url)

        # Send test notification
        result = apobj.notify(
            title="YamTrack Test Notification",
            body=(
                "This is a test notification from YamTrack. "
                "If you're seeing this, your notifications are working correctly!"
            ),
        )

        if result:
            messages.success(request, "Test notification sent successfully!")
        else:
            messages.error(request, "Failed to send test notification.")
    except Exception:
        logger.exception("Error sending notification")

    return redirect("notifications")


@require_GET
def appearance(request):
    """Render device-specific appearance preferences."""
    return render(request, "users/appearance.html")


@require_http_methods(["GET", "POST"])
def sidebar(request):
    """Render the sidebar settings page."""
    media_types = MediaTypes.values
    media_types.remove(MediaTypes.EPISODE.value)

    if request.method == "GET":
        return render(request, "users/sidebar.html", {"media_types": media_types})

    # Prevent demo users from updating preferences
    if request.user.is_demo:
        messages.error(request, "This section is view-only for demo accounts.")
        return redirect("sidebar")

    # Process form submission
    request.user.hide_from_search = "hide_disabled" in request.POST
    media_types_checked = request.POST.getlist("media_types_checkboxes")

    # Update user preferences for each media type
    for media_type in media_types:
        setattr(
            request.user,
            f"{media_type}_enabled",
            media_type in media_types_checked,
        )

    # Save changes and redirect
    request.user.save()
    messages.success(request, "Settings updated.")

    return redirect("sidebar")


@require_GET
def integrations(request):
    """Render the integrations settings page."""
    prefs = PlexImportSettings.objects.filter(user=request.user).first()
    selected = set(prefs.shows.values_list("pk", flat=True)) if prefs else set()
    shows = sorted(manual_shows(request.user), key=lambda row: row[1].item.title.casefold())
    selected.intersection_update(show.pk for _, show in shows)
    services = {
        "TubeArchivist": bool(settings.TUBEARCHIVIST_URL and settings.TUBEARCHIVIST_TOKEN),
        "Plex": bool(settings.PLEX_SERVER_URL and settings.PLEX_TOKEN),
        "Invidious": bool(settings.INVIDIOUS_URL),
    }
    return render(request, "users/integrations.html", {
        "service_configuration": services,
        "plex_enabled": prefs and prefs.enabled,
        "plex_prefs": prefs,
        "plex_intervals": PlexImportSettings.Interval.choices,
        "plex_job": plex_backfill.status(request.user.pk),
        "plex_shows": shows,
        "plex_selected": selected,
        "plex_blocked": BLOCKED,
        "spotify_configured": spotify.configured(),
        "spotify_connected": spotify.SpotifyConnection.objects.filter(user=request.user).defer("credentials").first(),
        "spotify_intervals": spotify.SpotifyConnection.Interval.choices,
    })


@require_http_methods(["GET", "POST"])
def plex_sync(request):
    """Start an explicit sync or poll the signed-in user's progress."""
    error = None
    if request.method == "POST":
        if request.user.is_demo:
            error = "Plex imports are disabled for demo accounts."
        else:
            try:
                plex_backfill.enqueue(request.user, set(request.POST.getlist("shows")))
            except PlexError as exc:
                error = str(exc)
        if not request.headers.get("HX-Request"):
            if error:
                messages.error(request, error)
            return redirect(reverse("integrations") + "#plex-import")
    return render(request, "users/plex_sync.html", {
        "plex_job": plex_backfill.status(request.user.pk),
        "plex_error": error,
    })


@require_POST
@transaction.atomic
def plex_import_settings(request):
    """Save only this user's linked manual series, retaining choices when paused."""
    target = reverse("integrations") + "#plex-import"
    if request.user.is_demo:
        messages.error(request, "Plex imports are disabled for demo accounts.")
        return redirect(target)
    enabled = request.POST.get("enabled") == "on"
    interval = request.POST.get("interval", "0")
    choices = {str(show.pk): ref for ref, show in manual_shows(request.user)}
    selected = set(request.POST.getlist("shows"))
    if interval not in {str(value) for value in PlexImportSettings.Interval.values}:
        messages.error(request, "Select a valid Plex sync interval.")
    elif not selected.issubset(choices):
        messages.error(request, "The series list has changed. Check your selection.")
    elif enabled and not selected:
        messages.error(request, "Select a manual series to enable Plex imports.")
    elif enabled and len({choices[key] for key in selected}) != len(selected):
        messages.error(request, "Select only one series per TMDB ID.")
    else:
        prefs, _ = PlexImportSettings.objects.select_for_update().get_or_create(user=request.user)
        hours = int(interval)
        if not enabled or not hours:
            prefs.next_sync = None
        elif hours != prefs.interval or not prefs.next_sync:
            prefs.next_sync = timezone.now() + timedelta(hours=hours)
        prefs.enabled = enabled
        prefs.interval = hours
        prefs.save(update_fields=["enabled", "interval", "next_sync"])
        prefs.shows.set(selected)
        messages.success(request, "Plex episode import settings saved.")
    return redirect(target)


@require_GET
def import_data(request):
    """Render the import data settings page."""
    import_tasks = request.user.get_import_tasks()
    music = listens(request.user).aggregate(
        first=Min("ended_at"), last=Max("ended_at"), ms=Sum(TRACK_TIME),
        plays=Count("id"),
        missing_duration=Count("id", filter=UNKNOWN_LENGTH),
        missing_id=Count("id", filter=Q(uri="")),
        missing_album=Count("id", filter=Q(album="")),
    )
    music["hours"], music["minutes"] = divmod((music["ms"] or 0) // 60000, 60)
    return render(request, "users/import_data.html", {
        "spotify_automatic": spotify.configured() and spotify.SpotifyConnection.objects.filter(
            user=request.user, interval__gt=0,
        ).exists(),
        "spotify_paused": cache.get("spotify:pause") or cache.get(f"spotify:search-disabled:{request.user.pk}"),
        "import_tasks": import_tasks, "music": music, "spotify_fields": spotify.FIELDS,
        "music_recaps": AnnualWrapped.objects.filter(user=request.user).order_by("-year").values_list("year", flat=True),
    })


@require_GET
def export_data(request):
    """Render the export data settings page."""
    return render(request, "users/export_data.html")

@require_GET
def advanced(request):
    """Render the advanced settings page."""
    return render(request, "users/advanced.html")

@require_GET
def about(request):
    """Render the about page."""
    return render(request, "users/about.html", {"version": settings.VERSION})


@require_POST
def delete_import_schedule(request):
    """Delete an import schedule."""
    task_name = request.POST.get("task_name")
    try:
        task = PeriodicTask.objects.get(
            name=task_name,
            kwargs__contains=f'"user_id": {request.user.id}',
        )
        task.delete()
        messages.success(request, "Import schedule deleted.")
    except PeriodicTask.DoesNotExist:
        messages.error(request, "Import schedule not found.")
    return redirect("import_data")


@require_POST
def regenerate_token(request):
    """Regenerate the token for the user."""
    while True:
        try:
            request.user.regenerate_token()
            messages.success(request, "Token regenerated successfully.")
            break
        except IntegrityError:
            continue
    return redirect("integrations")


@require_POST
def update_plex_usernames(request):
    """Update the Plex usernames for the user."""
    usernames = request.POST.get("plex_usernames", "")

    username_list = [u.strip() for u in usernames.split(",") if u.strip()]

    seen = set()
    deduplicated_usernames = [
        u for u in username_list if not (u in seen or seen.add(u))
    ]

    # Reconstruct with comma-space separation
    cleaned_usernames = ", ".join(deduplicated_usernames)

    if cleaned_usernames != request.user.plex_usernames:
        request.user.plex_usernames = cleaned_usernames
        request.user.save(update_fields=["plex_usernames"])
        messages.success(request, "Plex usernames updated successfully")

    return redirect("integrations")

@require_POST
def clear_search_cache(request):
    """Clear all cached search entries."""
    deleted = cache.delete_pattern("search_*")

    messages.success(
        request,
        f"Successfully cleared {deleted} search entr{pluralize(deleted, 'y,ies')}",
    )
    logger.info(
        "Successfully cleared %s search entries",
        deleted,
    )

    return redirect("advanced")
