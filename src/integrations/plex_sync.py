"""On-demand Plex backfill for explicitly selected manual shows."""

import logging
from time import monotonic
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from app.series_identity import BLOCKED, manual_shows
from integrations.plex_import import save_episode
from integrations.plex_library import PlexError, PlexLibraryClient
from integrations.plex_thumbnails import store_thumbnail

logger = logging.getLogger(__name__)
LEASE = 900


def selection(user, ids):
    """Reject stale, ambiguous, or foreign choices before reading Plex."""
    targets = {}
    found = set()
    for ref, show in manual_shows(user):
        if str(show.pk) not in ids:
            continue
        found.add(str(show.pk))
        if show.status in BLOCKED:
            continue
        if ref in targets:
            msg = "Select only one manual series per TMDB ID."
            raise PlexError(msg)
        targets[ref] = show
    if found != set(ids) or not targets:
        msg = "Select at least one linked series. Paused and dropped shows are skipped."
        raise PlexError(msg)
    return targets


def _key(user_id):
    return f"plex:backfill:{user_id}"


def status(user_id):
    """Return the current run or the last summary for this account."""
    key = _key(user_id)
    return cache.get(key) or cache.get(key + ":last")


def enqueue(user, ids):
    """Schedule one run per account without saving automatic import preferences."""
    from integrations.tasks import sync_plex_library  # noqa: PLC0415

    targets = selection(user, ids)
    PlexLibraryClient()  # Check configuration before queueing.
    key = _key(user.pk)
    job = {"id": uuid4().hex, "running": True, "label": "Queued"}
    if not cache.add(key, job, timeout=LEASE):
        return
    try:
        sync_plex_library.delay(
            user.pk,
            job["id"],
            {ref: show.pk for ref, show in targets.items()},
        )
    except Exception as exc:
        cache.delete(key)
        msg = "Could not queue Plex sync. Please try again."
        raise PlexError(msg) from exc


def _scan(user, selected, job, key):
    targets = selection(user, {str(pk) for pk in selected.values()})
    if {ref: show.pk for ref, show in targets.items()} != selected:
        msg = "Your series selection changed. Please start a new sync."
        raise PlexError(msg)
    client = PlexLibraryClient()
    seen = set()
    found = set()
    job.update(label="Scanning Plex", added=0, updated=0, unchanged=0, errors=0)
    cache.set(key, job, timeout=LEASE)
    next_report = monotonic() + 1
    for page in client.episode_pages():
        for episode in page:
            ref = episode.series_tmdb_id
            identity = (ref, episode.season_number, episode.episode_number)
            if ref not in targets or identity in seen:
                continue
            seen.add(identity)
            found.add(ref)
            result = save_episode(user, targets[ref], episode)
            if not result:
                job["errors"] += 1
                continue
            item, created, changed = result
            try:
                changed |= store_thumbnail(client, episode, item)
            except PlexError as exc:
                logger.warning("Plex thumbnail for item %s: %s", item.pk, exc)
                job["errors"] += 1
            if created:
                job["added"] += 1
            elif changed:
                job["updated"] += 1
            else:
                job["unchanged"] += 1
            if monotonic() >= next_report:
                cache.set(key, job, timeout=LEASE)
                next_report = monotonic() + 1
        cache.set(key, job, timeout=LEASE)
    job["missing"] = len(targets) - len(found)
    job["label"] = "Sync complete" if seen else "No matching episodes found"


def run_sync(user_id, job_id, selected):
    """Revalidate the selected series after the worker picks up the task."""
    key = _key(user_id)
    job = cache.get(key)
    if not job or job["id"] != job_id:
        return
    try:
        user = get_user_model().objects.get(pk=user_id, is_active=True, is_demo=False)
        _scan(user, selected, job, key)
    except PlexError as exc:
        job.update(label=str(exc), failed=True)
    except Exception:
        logger.exception("Plex sync failed for account %s", user_id)
        job.update(label="Plex sync failed. Please try again.", failed=True)
        raise
    finally:
        job.update(running=False, finished=timezone.now())
        cache.set(key + ":last", job, timeout=86400)
        cache.delete(key)
