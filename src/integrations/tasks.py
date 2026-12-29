import logging

from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.cache import cache

import events
from app.mixins import disable_fetch_releases
from app.models import MediaTypes
from app.templatetags import app_tags
from integrations.imports import (
    anilist,
    goodreads,
    helpers,
    hltb,
    imdb,
    kitsu,
    mal,
    simkl,
    spotify,
    steam,
    trakt,
    yamtrack,
)

logger = logging.getLogger(__name__)
ERROR_TITLE = "\n\n\n Couldn't import the following media: \n\n"


@shared_task(name="Schedule Plex library checks", ignore_result=True)
def schedule_plex_imports():
    """Dispatch only due library checks, one per account."""
    from integrations.plex_sync import schedule_due  # noqa: PLC0415

    schedule_due()


@shared_task(name="Sync selected manual series from Plex")
def sync_plex_library(user_id, job_id, selected):
    """Run a manual catalog backfill outside the web request."""
    from integrations.plex_sync import run_sync  # noqa: PLC0415

    run_sync(user_id, job_id, selected)


@shared_task(bind=True, name="Import Plex library episode", max_retries=3)
def import_plex_episode(self, user_id, rating_key, server_id=None):
    """Allow Plex time to finish indexing and generating episode artwork."""
    from integrations.plex_import import import_episode  # noqa: PLC0415
    from integrations.plex_library import PlexError  # noqa: PLC0415

    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    if not user:
        return
    try:
        import_episode(user, rating_key, server_id)
    except PlexError as exc:
        logger.warning("Plex library episode %s: %s", rating_key, exc)
        if not exc.permanent and self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc


@shared_task(name="Sync TubeArchivist deletion")
def sync_tubearchivist_deletion(job_id):
    """Resume one durable TubeArchivist deletion."""
    from integrations.tubearchivist import process_deletion  # noqa: PLC0415

    process_deletion(job_id)


@shared_task(name="Retry TubeArchivist deletions")
def retry_tubearchivist_deletions():
    """Recover due jobs, including jobs saved while the broker was unavailable."""
    from integrations.tubearchivist import due_deletions, enqueue_deletion  # noqa: PLC0415

    for job_id in due_deletions():
        enqueue_deletion(job_id)


@shared_task(name="Sync YouTube watched status")
def sync_youtube_watched(job_id):
    """Deliver a durable watched state to one external service."""
    from integrations.youtube_watched import process_watched  # noqa: PLC0415

    process_watched(job_id)


@shared_task(name="Retry YouTube watched status")
def retry_youtube_watched():
    """Recover deliveries after transient failures and unavailable brokers."""
    from integrations.youtube_watched import due_watches, enqueue_watch  # noqa: PLC0415

    for job_id in due_watches():
        enqueue_watch(job_id)


def format_media_type_display(count, media_type):
    """Format media type display with proper pluralization."""
    if count == 0:
        return None
    if count == 1:
        return f"{count} {dict(MediaTypes.choices).get(media_type, media_type)}"
    return f"{count} {app_tags.media_type_readable_plural(media_type)}"


def format_import_message(imported_counts, warning_messages=None):
    """Format the import result message based on counts and warnings."""
    parts = [
        format_media_type_display(count, media_type)
        for media_type, count in imported_counts.items()
    ]
    parts = [p for p in parts if p is not None]

    if not parts:
        info_message = "No media was imported."
    else:
        info_message = f"Imported {helpers.join_with_commas_and(parts)}."

    if warning_messages:
        return f"{info_message} {ERROR_TITLE} {warning_messages}"
    return info_message


def import_media(importer_func, identifier, user_id, mode, oauth_username=None):
    """Handle the import process for different media services."""
    user = get_user_model().objects.get(id=user_id)

    with disable_fetch_releases():
        if oauth_username is None:
            imported_counts, warnings = importer_func(
                identifier,
                user,
                mode,
            )
        else:
            imported_counts, warnings = importer_func(
                identifier,
                user,
                mode,
                username=oauth_username,
            )

    events.tasks.reload_calendar.delay()

    return format_import_message(imported_counts, warnings)


@shared_task(name="Import from Trakt")
def import_trakt(user_id, mode, token=None, username=None):
    """Celery task for importing media data from Trakt."""
    return import_media(trakt.importer, token, user_id, mode, username)


@shared_task(name="Import from SIMKL")
def import_simkl(token, user_id, mode, username=None):  # noqa: ARG001
    """Celery task for importing media data from SIMKL."""
    return import_media(simkl.importer, token, user_id, mode)


@shared_task(name="Import from MyAnimeList")
def import_mal(username, user_id, mode):
    """Celery task for importing anime and manga data from MyAnimeList."""
    return import_media(mal.importer, username, user_id, mode)


@shared_task(name="Import from AniList")
def import_anilist(username, user_id, mode):
    """Celery task for importing anime and manga data from AniList."""
    return import_media(anilist.importer, username, user_id, mode)


@shared_task(name="Import from Kitsu")
def import_kitsu(username, user_id, mode):
    """Celery task for importing anime and manga data from Kitsu."""
    return import_media(kitsu.importer, username, user_id, mode)


@shared_task(name="Refresh Spotify recent tracks", ignore_result=True)
def refresh_spotify_recent():
    from django.utils import timezone

    from integrations import spotify as spotify_api, spotify_catalog
    from integrations.models import SpotifyConnection

    if not spotify_api.configured():
        return
    due = SpotifyConnection.objects.filter(next_sync__lte=timezone.now()).exclude(interval=0)
    for pk in due.values_list("pk", flat=True):
        if cache.get("spotify:pause"):
            break
        try:
            spotify_api.refresh(pk, scheduled=True)
        except spotify_api.SpotifyError:
            logger.warning("Spotify refresh failed for connection %s", pk)
    for connection in SpotifyConnection.objects.exclude(interval=0).select_related("user"):
        lock = f"spotify-refresh:{connection.pk}"
        if cache.get("spotify:pause") or not cache.add(lock, True, timeout=240):
            continue
        try:
            spotify_api.fill_durations(connection)
            spotify_catalog.enrich_history(connection)
            spotify_catalog.queue_annual_artwork(connection)
            spotify_api.fill_ranking_covers(connection)
        except spotify_api.SpotifyError:
            logger.warning("Spotify metadata lookup failed for connection %s", connection.pk)
        finally:
            cache.delete(lock)


@shared_task(name="Import from Spotify")
def import_spotify(user_id, job):
    key = f"spotify-import:{user_id}:{job}"
    try:
        rows = cache.get(key)
        if rows is None:
            raise helpers.MediaImportError("Spotify upload expired. Please import again.")
        summary = spotify.import_rows(rows, user_id)
        cache.set(key + ":result", {"summary": summary}, timeout=3600)
        return summary
    except Exception:
        cache.set(key + ":result", {"error": "Import failed. Check Import History."}, timeout=3600)
        raise
    finally:
        cache.delete(key)


@shared_task(name="Import from Yamtrack")
def import_yamtrack(file, user_id, mode):
    """Celery task for importing media data from Yamtrack."""
    return import_media(yamtrack.importer, file, user_id, mode)


@shared_task(name="Import from HowLongToBeat")
def import_hltb(file, user_id, mode):
    """Celery task for importing media data from HowLongToBeat."""
    return import_media(hltb.importer, file, user_id, mode)

@shared_task(name="Import from Steam")
def import_steam(username, user_id, mode):
    """Celery task for importing game data from Steam."""
    return import_media(steam.importer, username, user_id, mode)

@shared_task(name="Import from IMDB")
def import_imdb(file, user_id, mode):
    """Celery task for importing media data from IMDB."""
    return import_media(imdb.importer, file, user_id, mode)

@shared_task(name="Import from GoodReads")
def import_goodreads(file, user_id, mode):
    """Celery task for importing media data from GoodReads."""
    return import_media(goodreads.importer, file, user_id, mode)
