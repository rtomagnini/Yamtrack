import logging

from django.core.cache import cache
from django.utils import timezone

import app
from app.models import MediaTypes, Sources, Status

logger = logging.getLogger(__name__)


class BaseWebhookProcessor:
    """Base class for webhook processors."""

    MEDIA_TYPE_MAPPING = {
        "Episode": MediaTypes.TV.value,
        "Movie": MediaTypes.MOVIE.value,
    }

    def process_payload(self, payload, user):
        """Process webhook payload."""
        raise NotImplementedError

    def _is_supported_event(self, event_type):
        """Check if event type is supported."""
        raise NotImplementedError

    def _is_played(self, payload):
        """Check if media is marked as played."""
        raise NotImplementedError

    def _extract_external_ids(self, payload):
        """Extract external IDs from payload."""
        raise NotImplementedError

    def _get_media_type(self, payload):
        """Get media type from payload."""
        raise NotImplementedError

    def _get_media_title(self, payload):
        """Get media title from payload."""
        raise NotImplementedError

    def _process_media(self, payload, user, ids):
        """Route processing based on media type."""
        media_type = self._get_media_type(payload)
        if not media_type:
            logger.debug("Ignoring unsupported media type")
            return

        title = self._get_media_title(payload)
        logger.info("Received webhook for %s: %s", media_type, title)

        if media_type == MediaTypes.TV.value:
            self._process_tv(payload, user, ids)
        elif media_type == MediaTypes.MOVIE.value:
            self._process_movie(payload, user, ids)

    def _process_tv(self, payload, user, ids):
        media_id, season_number, episode_number = self._find_tv_media_id(ids, payload)
        if not media_id:
            logger.warning("No matching TMDB ID found for TV show")
            return

        # First, check if there's a MANUAL TV show with this tmdb_id that the user is tracking
        if self._try_handle_manual_tv_episode(media_id, season_number, episode_number, payload, user):
            return

        self._process_resolved_tv(media_id, season_number, episode_number, payload, user)

    def _process_resolved_tv(self, media_id, season_number, episode_number, payload, user):
        tvdb_id = app.providers.tmdb.tv_with_seasons(media_id, [season_number])[
            "tvdb_id"
        ]

        if not tvdb_id:
            logger.warning("No TVDB ID found for TMDB ID: %s", media_id)
            return

        if user.anime_enabled:
            mapping_data = self._fetch_mapping_data()
            mal_id, episode_offset = self._get_mal_id_from_tvdb(
                mapping_data,
                int(tvdb_id),
                season_number,
                episode_number,
            )
            if mal_id:
                logger.info(
                    "Detected anime episode via MAL ID: %s, Episode: %d",
                    mal_id,
                    episode_offset,
                )
                self._handle_anime(mal_id, episode_offset, payload, user)
                return

        logger.info(
            "Detected TV episode via TMDB ID: %s, Season: %d, Episode: %d",
            media_id,
            season_number,
            episode_number,
        )
        self._handle_tv_episode(media_id, season_number, episode_number, payload, user)

    def _try_handle_manual_tv_episode(self, tmdb_id, season_number, episode_number, payload, user):
        """Try to handle TV episode for a MANUAL TV show with matching tmdb_id.
        
        Returns True if handled successfully, False otherwise.
        """
        # Find MANUAL TV Item with this tmdb_id
        manual_tv_item = app.models.Item.objects.filter(
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            tmdb_id=str(tmdb_id),
        ).first()

        if not manual_tv_item:
            logger.debug("No MANUAL TV show found with tmdb_id=%s", tmdb_id)
            return False

        logger.info(
            "Found MANUAL TV show '%s' with tmdb_id=%s",
            manual_tv_item.title,
            tmdb_id,
        )

        # Check if user is tracking this TV show
        tv_instance = app.models.TV.objects.filter(
            item=manual_tv_item,
            user=user,
        ).first()

        if not tv_instance:
            logger.info(
                "User %s is not tracking MANUAL TV show '%s'",
                user,
                manual_tv_item.title,
            )
            return False

        # Check status - skip if DROPPED or PAUSED
        if tv_instance.status in (Status.DROPPED.value, Status.PAUSED.value):
            logger.info(
                "Skipping MANUAL TV episode update for '%s' - status is %s",
                manual_tv_item.title,
                tv_instance.status,
            )
            return True  # Return True to indicate we handled it (by skipping)

        # Find the season for this TV show
        season_item = app.models.Item.objects.filter(
            media_id=manual_tv_item.media_id,
            source=Sources.MANUAL.value,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
        ).first()

        if not season_item:
            logger.info(
                "No MANUAL season %d found for TV show '%s'",
                season_number,
                manual_tv_item.title,
            )
            return False

        season_instance = app.models.Season.objects.filter(
            item=season_item,
            user=user,
            related_tv=tv_instance,
        ).first()

        if not season_instance:
            logger.info(
                "User %s is not tracking MANUAL season %d of '%s'",
                user,
                season_number,
                manual_tv_item.title,
            )
            return False

        # Check season status - skip if DROPPED or PAUSED
        if season_instance.status in (Status.DROPPED.value, Status.PAUSED.value):
            logger.info(
                "Skipping MANUAL season update for '%s' S%02d - status is %s",
                manual_tv_item.title,
                season_number,
                season_instance.status,
            )
            return True

        # Find the episode
        episode_item = app.models.Item.objects.filter(
            media_id=manual_tv_item.media_id,
            source=Sources.MANUAL.value,
            media_type=MediaTypes.EPISODE.value,
            season_number=season_number,
            episode_number=episode_number,
        ).first()

        if not episode_item:
            logger.info(
                "No MANUAL episode S%02dE%02d found for TV show '%s'",
                season_number,
                episode_number,
                manual_tv_item.title,
            )
            return False

        # Mark episode as watched if this is a scrobble event
        if self._is_played(payload):
            now = timezone.now().replace(second=0, microsecond=0)
            
            # Check for duplicate episode records
            latest_episode = (
                app.models.Episode.objects.filter(
                    item=episode_item,
                    related_season=season_instance,
                )
                .order_by("-end_date")
                .first()
            )

            should_create = True
            if latest_episode and latest_episode.end_date:
                time_diff = abs((now - latest_episode.end_date).total_seconds())
                threshold = 5
                if time_diff < threshold:
                    should_create = False
                    logger.debug(
                        "Skipping duplicate MANUAL episode record "
                        "(time difference: %d seconds): %s S%02dE%02d",
                        time_diff,
                        manual_tv_item.title,
                        season_number,
                        episode_number,
                    )

            if should_create:
                # Create episode entry directly with the MANUAL item
                app.models.Episode.objects.create(
                    related_season=season_instance,
                    item=episode_item,
                    end_date=now,
                )
                logger.info(
                    "Marked MANUAL episode as played: %s S%02dE%02d",
                    manual_tv_item.title,
                    season_number,
                    episode_number,
                )
        else:
            logger.debug(
                "MANUAL episode not marked as played (not scrobble): %s S%02dE%02d",
                manual_tv_item.title,
                season_number,
                episode_number,
            )

        return True

    def _process_movie(self, payload, user, ids):
        if ids["tmdb_id"]:
            tmdb_id = int(ids["tmdb_id"])
            mapping_data = self._fetch_mapping_data()
            mal_id = self._get_mal_id_from_tmdb_movie(mapping_data, tmdb_id)

            if mal_id and user.anime_enabled:
                logger.info("Detected anime movie with MAL ID: %s", mal_id)
                self._handle_anime(mal_id, 1, payload, user)
                return

            logger.info("Detected movie via TMDB ID: %s", tmdb_id)
            self._handle_movie(tmdb_id, payload, user)
        elif ids["imdb_id"]:
            logger.debug("No TMDB ID found, looking up via IMDB ID: %s", ids["imdb_id"])

            response = app.providers.tmdb.find(ids["imdb_id"], "imdb_id")
            if response.get("movie_results"):
                media_id = response["movie_results"][0]["id"]
                logger.info("Found matching TMDB ID: %s", media_id)
                self._handle_movie(media_id, payload, user)
            else:
                logger.warning(
                    "No matching TMDB ID found for IMDB ID: %s",
                    ids["imdb_id"],
                )
        else:
            logger.warning("No TMDB or IMDB ID found for movie, skipping processing")
            return

    def _find_tv_media_id(self, ids, payload):
        """Find TV media ID from external IDs."""
        # First, try to use TMDB ID directly if available
        if ids["tmdb_id"]:
            # Extract season and episode from Plex payload
            season_number = payload["Metadata"].get("parentIndex")
            episode_number = payload["Metadata"].get("index")
            
            if season_number is not None and episode_number is not None:
                # Prefer resolving the series via external episode-level IDs (imdb/tvdb)
                # because Plex sometimes returns an episode-level TMDB id. If imdb/tvdb
                # are present, use tmdb.find to retrieve the correct show id.
                for ext_id, ext_type in [
                    (ids.get("imdb_id"), "imdb_id"),
                    (ids.get("tvdb_id"), "tvdb_id"),
                ]:
                    if ext_id:
                        try:
                            response = app.providers.tmdb.find(ext_id, ext_type)
                            if response.get("tv_episode_results"):
                                result = response["tv_episode_results"][0]
                                return (
                                    result.get("show_id"),
                                    result.get("season_number"),
                                    result.get("episode_number"),
                                )
                        except Exception:
                            logger.debug("tmdb.find failed for %s=%s, falling back", ext_type, ext_id)

                try:
                    # Verify if TMDB ID actually exists as a show
                    logger.info(
                        "Attempting to use TMDB ID directly: %s, Season: %d, Episode: %d",
                        ids["tmdb_id"],
                        season_number,
                        episode_number,
                    )
                    app.providers.tmdb.tv(int(ids["tmdb_id"]))
                    logger.info("TMDB ID %s is valid", ids["tmdb_id"])
                    return int(ids["tmdb_id"]), season_number, episode_number
                except Exception as e:
                    logger.warning(
                        "TMDB ID %s is invalid (%s), checking for mapping...",
                        ids["tmdb_id"],
                        e,
                    )

                    # Look for external ID mapping
                    try:
                        mapping = app.models.ExternalIdMapping.objects.filter(
                            tmdb_id_plex=ids["tmdb_id"],
                            external_source="plex",
                            media_type=app.models.MediaTypes.TV.value,
                        ).first()

                        if mapping:
                            logger.info(
                                "Found mapping: Plex fake TMDB ID %s → Real TMDB ID %s (%s)",
                                ids["tmdb_id"],
                                mapping.real_tmdb_id,
                                mapping.title,
                            )
                            return int(mapping.real_tmdb_id), season_number, episode_number
                        else:
                            logger.error("No mapping found for Plex fake TMDB ID: %s", ids["tmdb_id"])
                    except Exception as mapping_error:
                        logger.error("Error checking ID mapping: %s", mapping_error)
        
        # Fallback to searching by other external IDs
        for ext_id, ext_type in [
            (ids["imdb_id"], "imdb_id"),
            (ids["tvdb_id"], "tvdb_id"),
        ]:
            if ext_id:
                response = app.providers.tmdb.find(ext_id, ext_type)
                if response.get("tv_episode_results"):
                    result = response["tv_episode_results"][0]
                    return (
                        result.get("show_id"),
                        result.get("season_number"),
                        result.get("episode_number"),
                    )
        return None, None, None

    def _fetch_mapping_data(self):
        """Fetch anime mapping data with caching."""
        data = cache.get("anime_mapping_data")
        if data is None:
            url = "https://raw.githubusercontent.com/Kometa-Team/Anime-IDs/refs/heads/master/anime_ids.json"
            data = app.providers.services.api_request("GITHUB", "GET", url)
            cache.set("anime_mapping_data", data)
        return data

    def _get_mal_id_from_tvdb(
        self,
        mapping_data,
        tvdb_id,
        season_number,
        episode_number,
    ):
        matching_entries = [
            entry
            for entry in mapping_data.values()
            if entry.get("tvdb_id") == tvdb_id
            and entry.get("tvdb_season") == season_number
            and "mal_id" in entry
        ]

        if not matching_entries:
            return None, None

        matching_entries.sort(key=lambda x: x.get("tvdb_epoffset", 0))
        for i, entry in enumerate(matching_entries):
            current_offset = entry.get("tvdb_epoffset", 0)
            next_offset = (
                matching_entries[i + 1].get("tvdb_epoffset", float("inf"))
                if i < len(matching_entries) - 1
                else float("inf")
            )

            if current_offset < episode_number <= next_offset:
                mal_id = self._parse_mal_id(entry["mal_id"])
                return mal_id, episode_number - current_offset

        return None, None

    def _get_mal_id_from_tmdb_movie(self, mapping_data, tmdb_movie_id):
        """Find MAL ID from TMDB movie mapping."""
        for key, entry in mapping_data.items():
            try:
                # Direct singular key
                if "tmdb_movie_id" in entry and str(entry.get("tmdb_movie_id")) == str(tmdb_movie_id) and "mal_id" in entry:
                    logger.debug("Found mapping entry %s -> mal_id=%s", key, entry.get("mal_id"))
                    return self._parse_mal_id(entry["mal_id"])

                # Plural key as list of tmdb ids
                if "tmdb_movie_ids" in entry and isinstance(entry.get("tmdb_movie_ids"), (list, tuple)):
                    if str(tmdb_movie_id) in [str(x) for x in entry.get("tmdb_movie_ids")]:
                        if "mal_id" in entry:
                            logger.debug("Found mapping entry %s -> mal_id=%s (via tmdb_movie_ids)", key, entry.get("mal_id"))
                            return self._parse_mal_id(entry["mal_id"])

                # Alternate key name
                if "tmdb_id" in entry and str(entry.get("tmdb_id")) == str(tmdb_movie_id) and "mal_id" in entry:
                    logger.debug("Found mapping entry %s -> mal_id=%s (via tmdb_id)", key, entry.get("mal_id"))
                    return self._parse_mal_id(entry["mal_id"])
            except Exception:
                # Protect mapping parsing from malformed entries
                logger.debug("Skipping malformed mapping entry %s", key)

        logger.debug("No MAL mapping found for TMDB movie id: %s", tmdb_movie_id)
        return None

    def _parse_mal_id(self, mal_id):
        """Parse MAL ID from potentially comma-separated string.

        mal_id: Either a single ID (int) or comma-separated string of IDs
        """
        if isinstance(mal_id, str) and "," in mal_id:
            return mal_id.split(",")[0].strip()
        return mal_id

    def _handle_movie(self, media_id, payload, user):
        """Handle movie playback event."""
        movie_metadata = app.providers.tmdb.movie(media_id)
        movie_item, created = app.models.Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            defaults={
                "title": movie_metadata["title"],
                "image": movie_metadata["image"],
                "runtime": movie_metadata.get("runtime"),
            },
        )
        
        # Update runtime if it was missing
        if not created and movie_item.runtime is None and movie_metadata.get("runtime"):
            movie_item.runtime = movie_metadata["runtime"]
            movie_item.save(update_fields=["runtime"])

        movie_instances = app.models.Movie.objects.filter(item=movie_item, user=user)
        current_instance = movie_instances.first()
        movie_played = self._is_played(payload)

        progress = 1 if movie_played else 0
        now = timezone.now().replace(second=0, microsecond=0)

        if current_instance and current_instance.status != Status.COMPLETED.value:
            current_instance.progress = progress

            if movie_played:
                current_instance.end_date = now
                current_instance.status = Status.COMPLETED.value

            elif current_instance.status != Status.IN_PROGRESS.value:
                current_instance.start_date = now
                current_instance.status = Status.IN_PROGRESS.value

            if current_instance.tracker.changed():
                current_instance.save()
                logger.info(
                    "Updated existing movie instance to status: %s",
                    current_instance.status,
                )
            else:
                logger.debug(
                    "No changes detected for existing movie instance: %s",
                    current_instance.item,
                )
        else:
            app.models.Movie.objects.create(
                item=movie_item,
                user=user,
                progress=progress,
                status=Status.COMPLETED.value
                if movie_played
                else Status.IN_PROGRESS.value,
                start_date=now if not movie_played else None,
                end_date=now if movie_played else None,
            )
            logger.info(
                "Created new movie instance with status: %s",
                Status.COMPLETED.value if movie_played else Status.IN_PROGRESS.value,
            )

    def _handle_tv_episode(
        self,
        media_id,
        season_number,
        episode_number,
        payload,
        user,
        *,
        require_listed=False,
    ):
        """Handle TV episode playback event."""
        tv_metadata = app.providers.tmdb.tv_with_seasons(media_id, [season_number])
        season_metadata = tv_metadata.get(f"season/{season_number}")
        if not season_metadata or (require_listed and not any(
            ep["episode_number"] == int(episode_number) for ep in season_metadata["episodes"]
        )):
            logger.warning("Missing TMDB episode %s S%sE%s", media_id, season_number, episode_number)
            return

        tv_item, _ = app.models.Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            defaults={
                "title": tv_metadata["title"],
                "image": tv_metadata["image"],
            },
        )

        # Check if TV instance already exists and has a status that should block updates
        existing_tv_instance = app.models.TV.objects.filter(
            item=tv_item,
            user=user,
        ).first()

        # If the user has this TV show with DROPPED or PAUSED status, skip processing
        if existing_tv_instance and existing_tv_instance.status in (
            Status.DROPPED.value,
            Status.PAUSED.value,
        ):
            logger.info(
                "Skipping TV episode update for '%s' - status is %s",
                tv_metadata["title"],
                existing_tv_instance.status,
            )
            return

        tv_instance, tv_created = app.models.TV.objects.get_or_create(
            item=tv_item,
            user=user,
            defaults={"status": Status.IN_PROGRESS.value},
        )

        if tv_created:
            logger.info("Created new TV instance: %s", tv_metadata["title"])
        elif tv_instance.status != Status.IN_PROGRESS.value:
            tv_instance.status = Status.IN_PROGRESS.value
            tv_instance.save()
            logger.info(
                "Updated TV instance status to %s: %s",
                Status.IN_PROGRESS.value,
                tv_metadata["title"],
            )

        season_item, _ = app.models.Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": tv_metadata["title"],
                "image": season_metadata["image"],
            },
        )

        season_instance, season_created = app.models.Season.objects.get_or_create(
            item=season_item,
            user=user,
            related_tv=tv_instance,
            defaults={"status": Status.IN_PROGRESS.value},
        )

        if season_created:
            logger.info(
                "Created new season instance: %s S%02d",
                tv_metadata["title"],
                season_number,
            )
        elif season_instance.status != Status.IN_PROGRESS.value:
            season_instance.status = Status.IN_PROGRESS.value
            season_instance.save()
            logger.info(
                "Updated season instance status to %s: %s S%02d",
                Status.IN_PROGRESS.value,
                tv_metadata["title"],
                season_number,
            )

        episode_item = season_instance.get_episode_item(episode_number, season_metadata)

        if self._is_played(payload):
            now = timezone.now().replace(second=0, microsecond=0)
            latest_episode = (
                app.models.Episode.objects.filter(
                    item=episode_item,
                    related_season=season_instance,
                )
                .order_by("-end_date")
                .first()
            )

            should_create = True
            # check for duplicate episode records,
            # sometimes webhooks are triggered multiple times #689
            if latest_episode and latest_episode.end_date:
                time_diff = abs((now - latest_episode.end_date).total_seconds())
                threshold = 5
                if time_diff < threshold:
                    should_create = False
                    logger.debug(
                        "Skipping duplicate episode record "
                        "(time difference: %d seconds): %s S%02dE%02d",
                        time_diff,
                        tv_metadata["title"],
                        season_number,
                        episode_number,
                    )

            if should_create:
                # Use season.watch() method with auto_complete=False to prevent 
                # automatic completion when watching last episode
                season_instance.watch(episode_number, now, auto_complete=False)
                logger.info(
                    "Marked episode as played: %s S%02dE%02d",
                    tv_metadata["title"],
                    season_number,
                    episode_number,
                )
        else:
            logger.debug(
                "Episode not marked as played: %s S%02dE%02d",
                tv_metadata["title"],
                season_number,
                episode_number,
            )

    def _handle_anime(self, media_id, episode_number, payload, user):
        """Handle anime playback event."""
        anime_metadata = app.providers.mal.anime(media_id)
        anime_item, _ = app.models.Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.MAL.value,
            media_type=MediaTypes.ANIME.value,
            defaults={
                "title": anime_metadata["title"],
                "image": anime_metadata["image"],
            },
        )

        anime_instances = app.models.Anime.objects.filter(item=anime_item, user=user)
        current_instance = anime_instances.first()

        if not self._is_played(payload):
            episode_number = max(0, episode_number - 1)

        now = timezone.now().replace(second=0, microsecond=0)
        is_completed = episode_number == anime_metadata["max_progress"]
        status = Status.COMPLETED.value if is_completed else Status.IN_PROGRESS.value

        if current_instance and current_instance.status != Status.COMPLETED.value:
            current_instance.progress = episode_number

            if is_completed:
                current_instance.end_date = now
                current_instance.status = status

            elif current_instance.status != Status.IN_PROGRESS.value:
                current_instance.start_date = now
                current_instance.status = status

            if current_instance.tracker.changed():
                current_instance.save()
                logger.info(
                    "Updated existing anime instance to status: %s with progress %d",
                    current_instance.status,
                    episode_number,
                )
            else:
                logger.debug(
                    "No changes detected for existing anime instance: %s",
                    current_instance.item,
                )
        else:
            app.models.Anime.objects.create(
                item=anime_item,
                user=user,
                progress=episode_number,
                status=status,
                start_date=now if not is_completed else None,
                end_date=now if is_completed else None,
            )
            logger.info(
                "Created new anime instance with status: %s and progress %d",
                status,
                episode_number,
            )
