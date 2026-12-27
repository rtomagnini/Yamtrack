import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone
from simple_history.utils import bulk_create_with_history, bulk_update_with_history

from app import media_type_config
from app.models import TV, Item, MediaManager, MediaTypes, Season, Sources, Status
from app.providers import comicvine, services, tmdb
from events.models import Event, SentinelDatetime

logger = logging.getLogger(__name__)


def fetch_releases(user=None, items_to_process=None):
    """Fetch and process releases for the calendar."""
    if items_to_process and items_to_process[0].source == Sources.MANUAL.value:
        return "Manual sources are not processed"

    items_to_process = items_to_process or get_items_to_process(user)
    if not items_to_process:
        return "No items to process"

    events_bulk = process_items(items_to_process)
    with transaction.atomic():
        items_updated = save_events(events_bulk)
        cleanup_invalid_events(events_bulk)

    start_returning_series(user=user, show_ids=[
        item.pk for item in items_to_process if item.media_type == MediaTypes.TV
    ])
    return generate_final_message(items_to_process, items_updated)


def process_items(items_to_process):
    """Process items and categorize them."""
    events_bulk = []
    anime_to_process = []

    for item in items_to_process:
        if item.media_type == MediaTypes.ANIME.value:
            anime_to_process.append(item)
        elif item.media_type == MediaTypes.TV.value:
            process_tv(item, events_bulk)
        elif item.media_type == MediaTypes.COMIC.value:
            process_comic(item, events_bulk)
        else:
            process_other(item, events_bulk)

    process_anime_bulk(anime_to_process, events_bulk)
    return events_bulk


def save_events(events_bulk):
    """Save events in bulk with proper conflict handling."""
    items_updated = set()

    # Get all existing events that match our bulk data
    existing_events = Event.objects.filter(
        item__in=[e.item for e in events_bulk],
    ).select_related("item")

    # Create lookup dictionaries - separate ones for null and non-null content_number
    existing_with_content = {
        (event.item_id, event.content_number): event
        for event in existing_events
        if event.content_number is not None
    }
    existing_without_content = {
        event.item_id: event
        for event in existing_events
        if event.content_number is None
    }

    # Split into creates and updates
    to_create = []
    to_update = []

    for event in events_bulk:
        if event.item not in items_updated:
            items_updated.add(event.item)

        if event.content_number is not None:
            key = (event.item_id, event.content_number)
            if key in existing_with_content:
                existing_event = existing_with_content[key]
                existing_event.datetime = event.datetime
                existing_event.air_date = event.air_date
                to_update.append(existing_event)
            else:
                to_create.append(event)
        elif event.item_id in existing_without_content:
            existing_event = existing_without_content[event.item_id]
            existing_event.datetime = event.datetime
            existing_event.air_date = event.air_date
            to_update.append(existing_event)
        else:
            to_create.append(event)

    # Perform bulk operations
    if to_create:
        Event.objects.bulk_create(to_create)

    if to_update:
        Event.objects.bulk_update(to_update, ["datetime", "air_date"])

    logger.info(
        "Successfully processed %d events (%d created, %d updated)",
        len(events_bulk),
        len(to_create),
        len(to_update),
    )

    return items_updated


def generate_final_message(items_to_process, items_updated):
    """Generate the final message summarizing the results."""
    processed_details = "\n".join(
        f"  - {item} ({item.get_media_type_display()})" for item in items_to_process
    )

    if items_updated:
        success_details = "\n".join(
            f"  - {item} ({item.get_media_type_display()})" for item in items_updated
        )
        return (
            f"Processed {len(items_to_process)} items:\n{processed_details}\n\n"
            f"Releases updated for {len(items_updated)} items:\n{success_details}"
        )

    return (
        f"Processed {len(items_to_process)} items:\n{processed_details}\n\n"
        f"No releases have been updated."
    )


def cleanup_invalid_events(events_bulk):
    """Remove events that are no longer valid based on updated items."""
    processed_items = {}

    for event in events_bulk:
        if event.content_number is not None:
            try:
                processed_items[event.item.id].add(event.content_number)
            except KeyError:
                processed_items[event.item.id] = {event.content_number}

    all_events = Event.objects.filter(
        item_id__in=processed_items.keys(),
    ).select_related("item")

    events_to_delete = []

    for event in all_events:
        if (
            event.content_number is not None
            and event.item_id in processed_items
            and event.content_number not in processed_items[event.item_id]
        ):
            logger.info(
                "Invalid event detected: %s - Number %s (scheduled for %s)",
                event.item,
                event.content_number,
                event.datetime,
            )
            events_to_delete.append(event.id)

    if events_to_delete:
        deleted_count = Event.objects.filter(id__in=events_to_delete).delete()[0]
        logger.info("Deleted %s invalid events for updated items", deleted_count)


def get_items_to_process(user=None):
    """Get items to process for the calendar."""
    media_types = [
        choice.value
        for choice in MediaTypes
        if choice not in {
            MediaTypes.SEASON, MediaTypes.EPISODE, MediaTypes.YOUTUBE,
            MediaTypes.YOUTUBE_VIDEO,
        }
    ]

    query = Q()

    for media_type in media_types:
        # Build query for this media type
        media_query = Q(media_type=media_type, **{f"{media_type}__isnull": False})

        # Add user filter if specified
        if user:
            media_query &= Q(**{f"{media_type}__user": user})

        query |= media_query

    # Exclude manual sources
    query &= ~Q(source=Sources.MANUAL.value)

    items = Item.objects.filter(query).distinct()

    return filter_items_to_fetch(items, user=user)


def filter_items_to_fetch(items, *, user=None):
    """Filter items that need calendar events according to specific rules.

    1. Always include if item has no events
    2. For items with events:
       - If comic: only include if latest event is within 365 days
       - If TV show: include active seasons, returning shows or future events
       - Other media types: only include if has future events
    """
    now = timezone.now()
    one_year_ago = now - timezone.timedelta(days=365)
    sentinel_datetime = datetime.min.replace(tzinfo=ZoneInfo("UTC"))

    # Handle TV items with a single optimized query
    tv_items = items.filter(media_type=MediaTypes.TV.value)
    tv_items_to_include = get_tv_items_to_include(
        tv_items, now, sentinel_datetime, user=user,
    )

    # Subquery for future events
    future_events = Event.objects.filter(
        item=OuterRef("pk"),
        datetime__gte=now,
    )

    # Subquery for latest comic event
    latest_comic_event = Event.objects.filter(
        item=OuterRef("pk"),
        item__media_type=MediaTypes.COMIC.value,
    ).order_by("-datetime")

    annotated = items.annotate(
        has_future_events=Exists(future_events),
        latest_comic_event_datetime=Subquery(latest_comic_event.values("datetime")[:1]),
    )

    tv_q = Q(id__in=tv_items_to_include)

    comic_q = Q(media_type=MediaTypes.COMIC.value) & (
        Q(event__isnull=True) | Q(latest_comic_event_datetime__gte=one_year_ago)
    )

    other_q = ~Q(media_type__in=[MediaTypes.TV.value, MediaTypes.COMIC.value]) & (
        Q(event__isnull=True) | Q(has_future_events=True)
    )

    return annotated.filter(tv_q | comic_q | other_q).distinct()


def get_tv_items_to_include(tv_items, now, sentinel_datetime, *, user=None):
    """Return list of TV item ids that passed the season checks."""
    if not tv_items.exists():
        return []

    tv_media_ids = list(tv_items.values_list("media_id", flat=True))

    season_events = Event.objects.filter(
        item__media_id__in=tv_media_ids,
        item__media_type=MediaTypes.SEASON.value,
    ).select_related("item")

    events_by_show = {}
    for ev in season_events:
        key = (ev.item.media_id, ev.item.source)
        events_by_show.setdefault(key, []).append(ev)

    tv_items_to_include = []

    active_seasons = Season.objects.filter(
        Q(status=Status.IN_PROGRESS.value) | Q(home_completion_pending=True)
        | Q(status=Status.COMPLETED, item__season_number__gt=0,
            related_tv__status__in=[Status.COMPLETED, Status.IN_PROGRESS]),
        related_tv__item_id=OuterRef("pk"),
        item__source=Sources.TMDB.value,
    )
    if user:
        active_seasons = active_seasons.filter(user=user)

    for tv_item in tv_items.annotate(has_active_season=Exists(active_seasons)):
        key = (tv_item.media_id, tv_item.source)
        show_events = events_by_show.get(key, [])

        if (
            tv_item.has_active_season
            or not show_events
            or any(ev.datetime >= now for ev in show_events)
            or all(ev.datetime == sentinel_datetime for ev in show_events)
        ):
            tv_items_to_include.append(tv_item.id)

    return tv_items_to_include


def start_returning_series(*, user=None, show_ids=None):
    """Start only the next regular season once its premiere is available."""
    if show_ids == []:
        return 0
    later = Season.objects.filter(
        related_tv_id=OuterRef("related_tv_id"),
        item__season_number__gt=OuterRef("item__season_number"),
    ).exclude(status=Status.PLANNING)
    following = Item.objects.filter(
        source=OuterRef("item__source"), media_id=OuterRef("item__media_id"),
        media_type=MediaTypes.SEASON, season_number__gt=OuterRef("item__season_number"),
    ).order_by("season_number")
    previous = Season.objects.filter(
        ~Exists(later), status=Status.COMPLETED, home_completion_pending=False,
        item__season_number__gt=0, item__source__in=[Sources.TMDB, Sources.MANUAL],
        related_tv__status__in=[Status.COMPLETED, Status.IN_PROGRESS],
    )
    if user:
        previous = previous.filter(user=user)
    if show_ids is not None:
        previous = previous.filter(related_tv__item_id__in=show_ids)
    candidates = list(previous.annotate(
        next_item=Subquery(following.values("pk")[:1]),
    ).filter(next_item__isnull=False).order_by())
    items = Item.objects.in_bulk({row.next_item for row in candidates})
    premieres = {
        event.item_id: event for event in Event.objects.filter(
            item_id__in=items, content_number=1,
        ).order_by()
    }
    manual_dates = {
        (key, number): day for key, number, day in Item.objects.filter(
            source=Sources.MANUAL, media_type=MediaTypes.EPISODE, episode_number=1,
            media_id__in={i.media_id for i in items.values() if i.source == Sources.MANUAL},
        ).values_list("media_id", "season_number", "air_date")
    }
    now = timezone.now()
    started = 0
    for row in candidates:
        item = items.get(row.next_item)
        if not item:
            continue
        event = premieres.get(item.pk)
        if item.source == Sources.MANUAL:
            day = manual_dates.get((item.media_id, item.season_number))
            if not day:
                continue
            event = Event(content_number=1, datetime=date_parser(day.isoformat()), air_date=day)
        if not event or event.datetime.year in (1, 9999):
            continue
        # A custom broadcast time may move the premiere within its local day.
        if MediaManager.episode_release(event, None).datetime > now and (
            event.air_date or timezone.localdate(event.datetime)
        ) > timezone.localdate(now):
            continue
        with transaction.atomic():
            show = TV.objects.select_for_update().filter(
                pk=row.related_tv_id, user_id=row.user_id, status__in=[Status.COMPLETED, Status.IN_PROGRESS],
            ).first()
            if not show or not previous.filter(pk=row.pk).exists():
                continue
            tracking = Season.objects.select_for_update().filter(related_tv=show, item=item).first()
            if tracking and tracking.status != Status.PLANNING:
                continue
            broadcast = tracking.broadcast_time if tracking else row.broadcast_time
            if MediaManager.episode_release(event, broadcast).datetime > now:
                continue
            if tracking:
                tracking.status = Status.IN_PROGRESS
                bulk_update_with_history([tracking], Season, fields=["status"])
            else:
                tracking = Season(user_id=row.user_id, item=item, related_tv=show,
                                  status=Status.IN_PROGRESS, broadcast_time=broadcast)
                bulk_create_with_history([tracking], Season)
            if show.status == Status.COMPLETED:
                show.status = Status.IN_PROGRESS
                bulk_update_with_history([show], TV, fields=["status"])
            started += 1
    return started


def process_anime_bulk(items, events_bulk):
    """Process multiple anime items and add events to the event list."""
    if not items:
        return

    anime_data = get_anime_schedule_bulk([item.media_id for item in items])

    for item in items:
        # it may not have the media_id if no matching anime was found
        episodes = anime_data.get(item.media_id)

        if episodes:
            for episode in episodes:
                episode_datetime = datetime.fromtimestamp(
                    episode["airingAt"],
                    tz=ZoneInfo("UTC"),
                )
                events_bulk.append(
                    Event(
                        item=item,
                        content_number=episode["episode"],
                        datetime=episode_datetime,
                    ),
                )
        else:
            logger.info(
                "Anime: %s (%s), not found in AniList",
                item.title,
                item.media_id,
            )
            process_other(item, events_bulk)


def get_anime_schedule_bulk(media_ids):
    """Get the airing schedule for multiple anime items from AniList API."""
    all_data = {}
    page = 1
    url = "https://graphql.anilist.co"
    query = """
    query ($ids: [Int], $page: Int) {
      Page(page: $page) {
        pageInfo {
          hasNextPage
        }
        media(idMal_in: $ids, type: ANIME) {
          idMal
          endDate {
            year
            month
            day
          }
          episodes
          airingSchedule {
            nodes {
              episode
              airingAt
            }
          }
        }
      }
    }
    """

    while True:
        variables = {"ids": media_ids, "page": page}
        response = services.api_request(
            "ANILIST",
            "POST",
            url,
            params={"query": query, "variables": variables},
        )

        for media in response["data"]["Page"]["media"]:
            airing_schedule = media["airingSchedule"]["nodes"]
            total_episodes = media["episodes"]
            mal_id = str(media["idMal"])

            # First check if we know the total episode count
            if total_episodes:
                if airing_schedule:
                    # Filter out episodes beyond the total count
                    original_length = len(airing_schedule)
                    airing_schedule = [
                        episode
                        for episode in airing_schedule
                        if episode["episode"] <= total_episodes
                    ]

                    # Log if any filtering occurred
                    if original_length > len(airing_schedule):
                        logger.info(
                            "Filtered episodes for MAL ID %s - keep only %s episodes",
                            mal_id,
                            total_episodes,
                        )

                # Add final episode if schedule is missing or incomplete
                if (
                    not airing_schedule
                    or airing_schedule[-1]["episode"] < total_episodes
                ):
                    end_date_timestamp = anilist_date_parser(media["endDate"])
                    if end_date_timestamp:
                        airing_schedule.append(
                            {"episode": total_episodes, "airingAt": end_date_timestamp},
                        )

            # Store the processed schedule
            all_data[mal_id] = airing_schedule

        if not response["data"]["Page"]["pageInfo"]["hasNextPage"]:
            break
        page += 1

    return all_data


def process_tv(tv_item, events_bulk):
    """Process TV item and create events for all seasons and episodes.

    Processes:
    1. Seasons with no events
    2. Seasons that are currently airing or tracked as in progress
    """
    logger.info("Processing TV show: %s", tv_item)

    try:
        # Get TV metadata and identify seasons to process
        seasons_to_process = get_seasons_to_process(tv_item)

        if not seasons_to_process:
            logger.info("%s - No seasons need processing", tv_item)
            return

        # Fetch and process season data
        process_tv_seasons(tv_item, seasons_to_process, events_bulk)

    except services.ProviderAPIError:
        logger.warning(
            "Failed to fetch metadata for %s",
            tv_item,
        )
    except Exception:
        logger.exception("Error processing %s", tv_item)


def get_seasons_to_process(tv_item):
    """Identify which seasons of a TV show need to be processed."""
    tv_metadata = tmdb.tv(tv_item.media_id)

    if not tv_metadata.get("related", {}).get("seasons"):
        logger.warning("No seasons found for TV show: %s", tv_item)
        return []

    # Get all season numbers
    season_numbers = [
        season["season_number"] for season in tv_metadata["related"]["seasons"]
    ]

    if not season_numbers:
        logger.warning("No valid seasons found for TV show: %s", tv_item)
        return []

    next_episode_season = tv_metadata.get("next_episode_season")

    # Get existing events for this TV show's seasons
    existing_season_events = Event.objects.filter(
        item__media_id=tv_item.media_id,
        item__source=tv_item.source,
        item__media_type=MediaTypes.SEASON.value,
    ).select_related("item")

    # Retry announced premieres whose first episode had no known date.
    seasons_with_events = {
        event.item.season_number for event in existing_season_events
        if event.content_number == 1 and event.datetime.year not in (1, 9999)
    }
    tracked_season_numbers = set(
        Season.objects.filter(
            Q(status=Status.IN_PROGRESS.value) | Q(home_completion_pending=True),
            related_tv__item=tv_item,
        ).values_list("item__season_number", flat=True),
    )

    seasons_to_process = []

    for season_num in season_numbers:
        if season_num not in seasons_with_events or season_num in tracked_season_numbers:
            seasons_to_process.append(season_num)
        elif next_episode_season and season_num >= next_episode_season:
            # Current or future season, process it
            seasons_to_process.append(season_num)

    if not seasons_to_process:
        return []

    logger.info(
        "%s - Processing %d seasons (Next episode season: %s)",
        tv_item,
        len(seasons_to_process),
        next_episode_season,
    )

    return seasons_to_process


def process_tv_seasons(tv_item, seasons_to_process, events_bulk):
    """Process specific seasons of a TV show."""
    # Fetch detailed data for seasons to process
    process_seasons_data = tmdb.tv_with_seasons(
        tv_item.media_id,
        seasons_to_process,
    )
    last_season_number = max(
        (
            season["season_number"]
            for season in process_seasons_data.get("related", {}).get("seasons", [])
        ),
        default=None,
    )

    # Process each season that needs processing
    for season_number in seasons_to_process:
        season_key = f"season/{season_number}"
        if season_key not in process_seasons_data:
            logger.warning(
                "Season %s data not found for %s",
                season_number,
                tv_item,
            )
            continue

        season_metadata = process_seasons_data[season_key]

        # Get or create season item
        season_item, _ = Item.objects.get_or_create(
            media_id=tv_item.media_id,
            source=tv_item.source,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": tv_item.title,
                "image": season_metadata["image"],
            },
        )

        if tv_item.source == Sources.TMDB.value and season_metadata.get("episodes"):
            sync_watched_season(season_item, season_metadata["episodes"], last_season_number)

        # Process episodes for this season
        process_season_episodes(season_item, season_metadata, events_bulk)


@transaction.atomic
def sync_watched_season(season_item, episodes, last_season_number=None):
    """Fill local episode metadata and reconcile completion requested from Home."""
    catalog = {episode["episode_number"]: episode for episode in episodes}
    episode_items = (
        Item.objects.select_for_update()
        .filter(
            Q(air_date__isnull=True) | Q(runtime__isnull=True) | Q(image__in=["", settings.IMG_NONE]),
            media_type=MediaTypes.EPISODE.value,
            media_id=season_item.media_id,
            source=season_item.source,
            season_number=season_item.season_number,
            episode_number__in=catalog,
        )
    )
    updated_items = []
    for item in episode_items:
        fields = Item.episode_metadata_fields(catalog[item.episode_number])
        changed = False
        if item.air_date is None and fields["air_date"] is not None:
            item.air_date = fields["air_date"]
            changed = True
        if item.runtime is None and fields["runtime"] is not None:
            item.runtime = fields["runtime"]
            changed = True
        if item.image in {"", settings.IMG_NONE} and fields["image"] not in {
            None, "", settings.IMG_NONE,
        }:
            item.image = fields["image"]
            changed = True
        if changed:
            updated_items.append(item)
    if updated_items:
        Item.objects.bulk_update(updated_items, ["air_date", "runtime", "image"])

    if last_season_number is None:
        return
    pending = Season.objects.select_related("related_tv").select_for_update().filter(
        item=season_item, home_completion_pending=True,
    )
    for season in pending:
        if season.status == Status.COMPLETED.value:
            watched = set(
                season.episodes.filter(end_date__isnull=False)
                .values_list("item__episode_number", flat=True),
            )
            if not catalog.keys() <= (watched | season.skipped_episode_numbers):
                season.status = Status.IN_PROGRESS.value
                bulk_update_with_history([season], Season, fields=["status"])
            elif (
                season_item.season_number == last_season_number
                and season.related_tv.status == Status.IN_PROGRESS.value
            ):
                tv = season.related_tv
                tv.status = Status.COMPLETED.value
                bulk_update_with_history([tv], TV, fields=["status"])
        Season.objects.filter(pk=season.pk).update(home_completion_pending=False)


def process_season_episodes(item, metadata, events_bulk):
    """Process episodes for a season and add them to events_bulk."""
    # Get TVMaze episode data if available
    tvmaze_map = {}
    if metadata.get("tvdb_id"):
        logger.info(
            "%s - TVDB ID found, fetching TVMaze episode data",
            item,
        )
        tvmaze_map = get_tvmaze_episode_map(metadata["tvdb_id"])
    else:
        logger.warning(
            "%s - No TVDB ID found, skipping TVMaze episode data",
            item,
        )

    # Skip if no episodes
    if not metadata.get("episodes"):
        logger.warning("%s - No episodes found in metadata", item)
        return

    # Process each episode
    for episode in metadata["episodes"]:
        episode_number = episode["episode_number"]
        season_number = metadata["season_number"]
        try:
            air_date = date.fromisoformat(episode["air_date"] or "")
        except (ValueError, TypeError):
            air_date = None

        episode_datetime = get_episode_datetime(
            episode,
            season_number,
            episode_number,
            tvmaze_map,
        )

        events_bulk.append(
            Event(
                item=item,
                content_number=episode_number,
                datetime=episode_datetime,
                air_date=air_date,
            ),
        )


def get_episode_datetime(episode, season_number, episode_number, tvmaze_map):
    """Determine the most accurate air datetime for an episode."""
    # First check if we have TVMaze data for this episode
    tvmaze_key = f"{season_number}_{episode_number}"
    tvmaze_airstamp = tvmaze_map.get(tvmaze_key)

    # Use TVMaze data if available
    if tvmaze_airstamp:
        return datetime.fromisoformat(tvmaze_airstamp)

    # Fall back to TMDB data (date only)
    if episode["air_date"]:
        try:
            return date_parser(episode["air_date"])
        except ValueError:
            logger.warning(
                "Invalid air date for S%sE%s from TMDB: %s",
                season_number,
                episode_number,
                episode["air_date"],
            )

    # Default values for missing/invalid dates
    return datetime.min.replace(tzinfo=ZoneInfo("UTC"))


def get_tvmaze_episode_map(tvdb_id):
    """Fetch and process episode data from TVMaze using TVDB ID with caching."""
    # Check cache first for the processed map
    cache_key = f"tvmaze_map_{tvdb_id}"
    cached_map = cache.get(cache_key)

    if cached_map:
        logger.info("%s - Using cached TVMaze episode map", tvdb_id)
        return cached_map

    show_response = get_tvmaze_response(tvdb_id)

    # Process episodes into the map format we need
    tvmaze_map = {}

    if show_response:
        episodes = show_response["_embedded"]["episodes"]

        for ep in episodes:
            season_num = ep.get("season")
            episode_num = ep.get("number")
            if season_num is not None and episode_num is not None:
                key = f"{season_num}_{episode_num}"
                tvmaze_map[key] = ep.get("airstamp")

    cache.set(cache_key, tvmaze_map)
    logger.info(
        "%s - Cached TVMaze episode map with %d entries",
        tvdb_id,
        len(tvmaze_map),
    )

    return tvmaze_map


def get_tvmaze_response(tvdb_id):
    """Fetch episode data from TVMaze using TVDB ID."""
    # First, lookup the TVMaze ID using the TVDB ID
    lookup_url = f"https://api.tvmaze.com/lookup/shows?thetvdb={tvdb_id}"
    try:
        lookup_response = services.api_request("TVMaze", "GET", lookup_url)
    except requests.exceptions.HTTPError as err:
        if err.response.status_code == requests.codes.not_found:
            logger.warning(
                "TVMaze lookup failed for TVDB ID %s - %s",
                tvdb_id,
                err.response.text,
            )
        else:
            logger.warning(
                "%s - TVMaze lookup error: %s",
                tvdb_id,
                err.response.text,
            )
        lookup_response = {}

    if not lookup_response:
        logger.warning("%s - No TVMaze lookup response for TVDB ID", tvdb_id)
        return {}

    tvmaze_id = lookup_response.get("id")

    if not tvmaze_id:
        logger.warning("%s - TVMaze ID not found for TVDB ID", tvdb_id)
        return {}

    # Now fetch the show with embedded episodes
    show_url = f"https://api.tvmaze.com/shows/{tvmaze_id}?embed=episodes"

    try:
        return services.api_request("TVMaze", "GET", show_url)
    except requests.exceptions.HTTPError:
        return {}


def process_comic(item, events_bulk):
    """Process comic item and add events to the event list."""
    logger.info("Fetching releases for %s", item)
    try:
        metadata = services.get_media_metadata(
            item.media_type,
            item.media_id,
            item.source,
        )
    except services.ProviderAPIError:
        logger.warning(
            "Failed to fetch metadata for %s",
            item,
        )

    # get latest event
    latest_event = Event.objects.filter(item=item).order_by("-datetime").first()
    last_issue_event_number = latest_event.content_number if latest_event else 0
    last_published_issue_number = metadata["max_progress"]
    if last_issue_event_number == last_published_issue_number:
        return

    # add latest issue
    try:
        issue_metadata = comicvine.issue(metadata["last_issue_id"])
    except services.ProviderAPIError:
        logger.warning(
            "Failed to fetch issue metadata for %s",
            item,
        )
        return

    if issue_metadata["store_date"]:
        issue_datetime = date_parser(issue_metadata["store_date"])
    elif issue_metadata["cover_date"]:
        issue_datetime = date_parser(issue_metadata["cover_date"])
    else:
        return

    events_bulk.append(
        Event(
            item=item,
            content_number=last_published_issue_number,
            datetime=issue_datetime,
        ),
    )


def process_other(item, events_bulk):
    """Process other types of items and add events to the event list."""
    logger.info("Fetching releases for %s", item)
    try:
        metadata = services.get_media_metadata(
            item.media_type,
            item.media_id,
            item.source,
        )
    except services.ProviderAPIError:
        logger.warning(
            "Failed to fetch metadata for %s",
            item,
        )
        return

    date_key = media_type_config.get_date_key(item.media_type)

    if date_key in metadata["details"] and metadata["details"][date_key]:
        try:
            content_datetime = date_parser(metadata["details"][date_key])
        except ValueError:
            pass
        else:
            content_number = (
                None
                if item.media_type == MediaTypes.MOVIE.value
                else metadata["max_progress"]
            )
            events_bulk.append(
                Event(
                    item=item,
                    content_number=content_number,
                    datetime=content_datetime,
                ),
            )

    elif item.source == Sources.MANGAUPDATES.value and metadata["max_progress"]:
        # MangaUpdates doesn't have an end date, so use a placeholder
        content_datetime = datetime.min.replace(tzinfo=ZoneInfo("UTC"))
        events_bulk.append(
            Event(
                item=item,
                content_number=metadata["max_progress"],
                datetime=content_datetime,
            ),
        )


def date_parser(date_str):
    """Parse string in %Y-%m-%d to datetime. Raises ValueError if invalid."""
    year_only_parts = 1
    year_month_parts = 2
    default_month_day = "-01-01"
    default_day = "-01"
    # Preprocess the date string
    parts = date_str.split("-")
    if len(parts) == year_only_parts:
        date_str += default_month_day
    elif len(parts) == year_month_parts:
        # Year and month are provided, append "-01"
        date_str += default_day

    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=ZoneInfo("UTC"))
    # Set to max time and add UTC timezone
    return dt.replace(
        hour=SentinelDatetime.HOUR,
        minute=SentinelDatetime.MINUTE,
        second=SentinelDatetime.SECOND,
        microsecond=SentinelDatetime.MICROSECOND,
        tzinfo=ZoneInfo("UTC"),
    )


def anilist_date_parser(start_date):
    """Parse the start date from AniList to a timestamp."""
    if not start_date["year"]:
        return None

    month = start_date["month"] or 1
    day = start_date["day"] or 1

    # Create date with max time
    dt = datetime(
        start_date["year"],
        month,
        day,
        hour=SentinelDatetime.HOUR,
        minute=SentinelDatetime.MINUTE,
        second=SentinelDatetime.SECOND,
        microsecond=SentinelDatetime.MICROSECOND,
        tzinfo=ZoneInfo("UTC"),
    )

    return dt.timestamp()
