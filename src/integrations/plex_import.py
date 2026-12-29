"""Add Plex episodes to the manual catalog without creating playback records."""

import logging

from django.conf import settings
from django.db import transaction

from app.models import TV, Item, MediaTypes, Sources
from app.series_identity import BLOCKED, manual_shows
from integrations.plex_library import PlexError, PlexLibraryClient
from integrations.plex_thumbnails import store_thumbnail

logger = logging.getLogger(__name__)


def active_shows(user):
    """Recheck the current selection even for queued and retried events."""
    return TV.objects.filter(
        user=user,
        item__source=Sources.MANUAL,
        pleximportsettings__user=user,
        pleximportsettings__enabled=True,
    ).exclude(status__in=BLOCKED)


def _catalog_item(user, episode):
    ref = episode.series_tmdb_id
    selected = set(active_shows(user).values_list("pk", flat=True))
    matches = {
        show.item_id: show
        for key, show in manual_shows(user)
        if key == ref and show.pk in selected
    }
    if len(matches) != 1:
        logger.info("Plex TMDB %s: %s eligible manual series", ref, len(matches))
        return None
    show = next(iter(matches.values()))
    result = save_episode(user, show, episode)
    return result[0] if result else None


@transaction.atomic
def save_episode(user, show, episode):
    """Save a matched episode, rechecking ownership and tracking status."""
    ref = episode.series_tmdb_id
    eligible = TV.objects.select_for_update().exclude(status__in=BLOCKED)
    if not eligible.filter(pk=show.pk, user=user, item=show.item).exists():
        return None
    fields = {
        "source": Sources.MANUAL,
        "media_id": show.item.media_id,
        "season_number": episode.season_number,
    }
    season, _ = Item.objects.get_or_create(
        **fields,
        media_type=MediaTypes.SEASON,
        defaults={"title": show.item.title, "image": show.item.image},
    )
    if season.tmdb_id and season.tmdb_id != ref:
        logger.warning("Plex: conflicting TMDB reference for season %s", season.pk)
        return None

    title = episode.title[:255] or f"Episode {episode.episode_number}"
    item, created = Item.objects.select_for_update().get_or_create(
        **fields,
        media_type=MediaTypes.EPISODE,
        episode_number=episode.episode_number,
        defaults={
            "title": title,
            "image": settings.IMG_NONE,
            "runtime": episode.runtime,
            "air_date": episode.air_date,
        },
    )
    changes = {}
    if not created:
        # Keep manual corrections, even on redelivery of the same notification.
        if not item.runtime and episode.runtime:
            changes["runtime"] = episode.runtime
        if not item.air_date and episode.air_date:
            changes["air_date"] = episode.air_date
        if not item.title and episode.title:
            changes["title"] = title
        if changes:
            for field, value in changes.items():
                setattr(item, field, value)
            item.save(update_fields=changes)
    logger.info(
        "Plex: %s manual item %s for TMDB %s S%sE%s",
        "created" if created else "matched",
        item.pk,
        ref,
        episode.season_number,
        episode.episode_number,
    )
    return item, created, bool(changes)


def import_episode(user, rating_key, server_id=None):
    """Fetch trusted metadata and commit the catalog before downloading artwork."""
    if not active_shows(user).exists():
        return
    client = PlexLibraryClient()
    if server_id and not client.matches_server(server_id):
        logger.info("Plex: ignoring event from another server")
        return
    episode = client.episode(rating_key)
    if not episode.series_tmdb_id:
        logger.info("Plex: no series TMDB ID for episode %s", rating_key)
        return
    item = _catalog_item(user, episode)
    if item is None or (item.image and item.image != settings.IMG_NONE):
        return
    if not episode.thumbnail:
        msg = "Plex: episode saved, thumbnail not available yet."
        raise PlexError(msg)
    store_thumbnail(client, episode, item)
