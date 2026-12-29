"""Access Plex library metadata, file scans and playback state."""

# These exceptions contain redacted messages intended for the status page.
# ruff: noqa: EM101, EM102, TRY003

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from http import HTTPStatus
from urllib.parse import urlsplit

import requests
from django.conf import settings

PLEX_PAGE_SIZE = 500
MAX_SEASON = 9999
MAX_EPISODE = 2_147_483_647


class PlexError(Exception):
    """A Plex API failure that can be safely displayed to the user."""

    def __init__(self, message, *, permanent=False):
        """Flag configuration failures that need a manual retry."""
        super().__init__(message)
        self.permanent = permanent


@dataclass(frozen=True, slots=True)
class PlexEpisode:
    """Catalog data only. Reading an episode never creates a watch."""

    rating_key: str
    series_key: str | None
    season_key: str | None
    library_key: str | None
    series_tmdb_id: str | None
    series_title: str
    title: str
    season_number: int
    episode_number: int
    duration_ms: int | None
    air_date: date | None
    added_at: datetime | None
    thumbnail: str | None
    summary: str
    resolution: str
    files: tuple[str, ...] = field(repr=False)

    @property
    def runtime(self):
        """Round to the nearest minute for Yamtrack, keeping short episodes."""
        return max(1, (self.duration_ms + 30000) // 60000) if self.duration_ms else None


def _number(value, *, zero=False):
    """Accept only bounded, non-negative Plex integers or decimal strings."""
    if not re.fullmatch(r"[0-9]{1,18}", str(value)):
        return None
    number = int(value)
    return number if zero or number else None


def _key(value):
    return str(number) if (number := _number(value)) else None


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _objects(value):
    return (
        [row for row in value if isinstance(row, dict)]
        if isinstance(value, list)
        else []
    )


def _unique_tmdb(ids):
    values = {value for value in ids if value}
    if len(values) > 1:
        raise PlexError("Plex: conflicting TMDB series IDs.", permanent=True)
    return next(iter(values), None)


def _show_tmdb(show):
    guids = [show.get("guid"), *(row.get("id") for row in _objects(show.get("Guid")))]
    return _unique_tmdb(
        _key(match[1])
        for guid in guids
        if (match := re.fullmatch(r"tmdb://([0-9]+)", _text(guid)))
    )


def _air_date(value):
    try:
        return date.fromisoformat(_text(value))
    except ValueError:
        return None


def _added_at(value):
    try:
        return (
            datetime.fromtimestamp(seconds, UTC)
            if (seconds := _number(value))
            else None
        )
    except (ValueError, OverflowError, OSError):
        return None


class PlexLibraryClient:
    """Use only the configured Plex server for all library operations."""

    def __init__(self):
        """Validate the server URL and owner token without connecting."""
        self.url = (settings.PLEX_SERVER_URL or "").strip().rstrip("/")
        self.token = (settings.PLEX_TOKEN or "").strip()
        try:
            parsed = urlsplit(self.url)
            valid = (
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and not (
                    parsed.username
                    or parsed.password
                    or parsed.query
                    or parsed.fragment
                )
            )
        except ValueError:
            valid = False
        if not valid or not self.token:
            raise PlexError(
                "Plex: configure PLEX_SERVER_URL and PLEX_TOKEN.",
                permanent=True,
            )

    def request(self, method, path, *, params=None, image=False):
        """Keep credentials in headers and redact server and network errors."""
        try:
            options = {"params": params} if params is not None else {}
            accept = "application/json"
            if image:
                options["stream"] = True
                accept = "image/jpeg, image/png, image/webp"
            response = requests.request(
                method,
                f"{self.url}{path}",
                headers={"X-Plex-Token": self.token, "Accept": accept},
                timeout=(5, 15),
                allow_redirects=False,
                **options,
            )
        except requests.RequestException:
            raise PlexError("Plex: cannot connect to the server.") from None
        if response.status_code not in {200, 201, 202, 204}:
            if image:
                response.close()
            raise PlexError(
                f"Plex returned HTTP {response.status_code}.",
                permanent=response.status_code in {400, 401, 403, 404, 405}
                or HTTPStatus.MULTIPLE_CHOICES
                <= response.status_code
                < HTTPStatus.BAD_REQUEST,
            )
        return response

    def matches_server(self, server_id):
        """Plex rating keys are only unique within one server."""
        try:
            identity = self.request("GET", "/").json()["MediaContainer"]
            return identity["machineIdentifier"] == server_id
        except (ValueError, KeyError, TypeError):
            raise PlexError("Plex: missing server identity.") from None

    def _sections(self):
        response = self.request("GET", "/library/sections")
        try:
            payload = response.json()
            sections = payload["MediaContainer"].get("Directory", [])
        except (ValueError, TypeError, KeyError, AttributeError):
            raise PlexError("Plex: invalid library list response.") from None
        if not isinstance(sections, list) or not all(
            isinstance(section, dict) for section in sections
        ):
            raise PlexError("Plex: invalid library list response.")
        return sections

    def section(self, library_name):
        """Resolve exactly one library; never silently select another section."""
        matches = [
            section
            for section in self._sections()
            if str(section.get("title", "")).casefold() == library_name.casefold()
        ]
        if len(matches) != 1:
            raise PlexError(
                "Plex: the configured YouTube library is missing or ambiguous.",
                permanent=True,
            )
        section_id = str(matches[0].get("key", ""))
        if not section_id.isascii() or not section_id.isdigit():
            raise PlexError("Plex: invalid library section ID.", permanent=True)
        return matches[0]

    def scan(self, library_name):
        """Discover the section ID and request a file scan of that library."""
        section = self.section(library_name)
        self.request("POST", f"/library/sections/{section['key']}/refresh")

    @staticmethod
    def _metadata(response):
        try:
            container = response.json()["MediaContainer"]
            items = container.get("Metadata", [])
        except (ValueError, TypeError, KeyError, AttributeError):
            raise PlexError("Plex: invalid video metadata response.") from None
        if not isinstance(items, list) or not all(
            isinstance(item, dict) for item in items
        ):
            raise PlexError("Plex: invalid video metadata response.")
        return container, items

    @staticmethod
    def matches_video(item, video_id):
        """Match a complete external ID in a media filename, never a title."""
        pattern = re.compile(
            rf"(?<![A-Za-z0-9_-]){re.escape(video_id)}(?![A-Za-z0-9_-])",
        )
        for media in item.get("Media", []):
            for part in media.get("Part", []):
                filename = (
                    str(part.get("file", "")).replace("\\", "/").rsplit("/", 1)[-1]
                )
                if pattern.search(filename):
                    return True
        return False

    def _item(self, key, kind):
        container, items = self._metadata(
            self.request(
                "GET",
                f"/library/metadata/{key}",
                params={"includeGuids": 1, "includeMedia": 1},
            ),
        )
        if len(items) != 1 or str(items[0].get("ratingKey")) != key:
            raise PlexError("Plex: missing or mismatched metadata.")
        if items[0].get("type") != kind:
            raise PlexError("Plex: unexpected library item type.", permanent=True)
        return {"librarySectionID": container.get("librarySectionID"), **items[0]}

    def episode(self, rating_key: str | int) -> PlexEpisode:
        """Resolve an episode and its series without using the episode's TMDB ID."""
        key = _key(rating_key)
        if not key:
            raise PlexError("Plex: invalid episode rating key.", permanent=True)
        return self._parse_episode(key, self._item(key, "episode"))

    def _parse_episode(self, key, item, shows=None):
        season = _number(item.get("parentIndex"), zero=True)
        number = _number(item.get("index"), zero=True)
        if (
            season is None
            or season > MAX_SEASON
            or number is None
            or number > MAX_EPISODE
        ):
            raise PlexError("Plex: missing or invalid episode numbering.")

        versions = _objects(item.get("Media"))
        parts = [_objects(version.get("Part")) for version in versions]
        files = tuple(
            path
            for group in parts
            for part in group
            if (path := _text(part.get("file")))
        )
        # A series folder tag is authoritative for manually numbered libraries.
        tmdb = _unique_tmdb(
            _key(ref)
            for path in files
            for ref in re.findall(
                r"\{tmdb-([0-9]+)\}",
                path.replace("\\", "/").rpartition("/")[0],
                re.IGNORECASE,
            )
        )
        series_key = _key(item.get("grandparentRatingKey"))
        series_title = _text(item.get("grandparentTitle"))
        series = item.get("Grandparent")
        if not tmdb:
            tmdb = _unique_tmdb(
                (
                    _show_tmdb(series) if isinstance(series, dict) else None,
                    _show_tmdb({"guid": item.get("grandparentGuid")}),
                ),
            )
        if not tmdb and series_key and shows is not None:
            tmdb = shows.get(series_key)
        elif not tmdb and series_key:
            show = self._item(series_key, "show")
            tmdb = _show_tmdb(show)
            series_title = series_title or _text(show.get("title"))

        # Versions are alternatives. Only sum parts within the same version.
        duration = _number(item.get("duration"))
        for version, group in zip(versions, parts, strict=True):
            if duration:
                break
            duration = _number(version.get("duration"))
            if not duration and group:
                lengths = [_number(part.get("duration")) for part in group]
                if all(lengths):
                    duration = sum(lengths)

        thumb = _text(item.get("thumb")).partition("?")[0]
        if not re.fullmatch(rf"/library/metadata/{key}/thumb(?:/[0-9]+)?", thumb):
            thumb = None
        return PlexEpisode(
            rating_key=key,
            series_key=series_key,
            season_key=_key(item.get("parentRatingKey")),
            library_key=_key(item.get("librarySectionID")),
            series_tmdb_id=tmdb,
            series_title=series_title,
            title=_text(item.get("title")),
            season_number=season,
            episode_number=number,
            duration_ms=duration,
            air_date=_air_date(item.get("originallyAvailableAt")),
            added_at=_added_at(item.get("addedAt")),
            thumbnail=thumb,
            summary=_text(item.get("summary")),
            resolution=_text(versions[0].get("videoResolution")) if versions else "",
            files=files,
        )

    def _pages(self, section, kind):
        offset = 0
        seen = set()
        while True:
            container, items = self._metadata(
                self.request(
                    "GET",
                    f"/library/sections/{section}/all",
                    params={
                        "type": kind,
                        "includeMedia": 1,
                        "includeGuids": 1,
                        "X-Plex-Container-Start": offset,
                        "X-Plex-Container-Size": PLEX_PAGE_SIZE,
                    },
                ),
            )
            total = _number(container.get("totalSize"), zero=True)
            if not items:
                if total and offset < total:
                    raise PlexError("Plex: incomplete library response.")
                break
            keys = {_key(row.get("ratingKey")) for row in items}
            if keys <= seen:
                raise PlexError("Plex: library pagination did not advance.")
            seen.update(keys)
            yield items
            offset += len(items)
            if (total is not None and offset >= total) or (
                total is None and len(items) < PLEX_PAGE_SIZE
            ):
                break

    def _episode_rows(self, page, shows):
        for row in page:
            rating_key = _key(row.get("ratingKey"))
            if row.get("type") != "episode" or not rating_key:
                continue
            try:
                episode = self._parse_episode(rating_key, row, shows)
            except PlexError:
                continue
            if episode.series_tmdb_id:
                yield episode

    def episode_pages(self):
        """Read series GUIDs once per TV library, then resolve episodes in batches."""
        for section in self._sections():
            if section.get("type") != "show":
                continue
            key = _key(section.get("key"))
            if not key:
                raise PlexError("Plex: invalid TV library key.")
            shows = {}
            for page in self._pages(key, 2):
                for row in page:
                    if show_key := _key(row.get("ratingKey")):
                        try:
                            shows[show_key] = _show_tmdb(row)
                        except PlexError:
                            shows[show_key] = None
            for page in self._pages(key, 4):
                yield self._episode_rows(page, shows)

    def _matching_keys(self, items, video_id):
        found = set()
        for item in items:
            if self.matches_video(item, video_id):
                key = str(item.get("ratingKey", ""))
                if not key.isascii() or not key.isdigit():
                    raise PlexError("Plex: invalid video rating key.", permanent=True)
                found.add(key)
        return found

    def resolve_video(self, library_name, video_id):
        """Page through leaf items, rejecting missing and ambiguous matches."""
        section = self.section(library_name)
        offset = 0
        found = set()
        seen = set()
        while True:
            response = self.request(
                "GET",
                f"/library/sections/{section['key']}/all",
                params={
                    "type": 4 if section.get("type") == "show" else 1,
                    "includeMedia": 1,
                    "X-Plex-Container-Start": offset,
                    "X-Plex-Container-Size": PLEX_PAGE_SIZE,
                },
            )
            container, items = self._metadata(response)
            if not items:
                break
            keys = {str(item.get("ratingKey", "")) for item in items}
            if keys <= seen:
                raise PlexError("Plex: library pagination did not advance.")
            seen.update(keys)
            found.update(self._matching_keys(items, video_id))
            if len(found) > 1:
                raise PlexError(
                    "Plex: multiple library items match this YouTube video.",
                    permanent=True,
                )
            offset += len(items)
            try:
                total = (
                    int(container["totalSize"]) if "totalSize" in container else None
                )
            except (ValueError, TypeError):
                raise PlexError("Plex: invalid library pagination response.") from None
            if (total is not None and offset >= total) or (
                total is None and len(items) < PLEX_PAGE_SIZE
            ):
                break
        if not found:
            raise PlexError("Plex: YouTube video not found in the configured library.")
        return found.pop()

    def video(self, rating_key, video_id):
        """Verify a saved Plex ID still identifies the same YouTube file."""
        if not rating_key.isascii() or not rating_key.isdigit():
            raise PlexError("Plex: invalid video rating key.", permanent=True)
        _, items = self._metadata(
            self.request("GET", f"/library/metadata/{rating_key}"),
        )
        if len(items) != 1 or not self.matches_video(items[0], video_id):
            raise PlexError(
                "Plex: saved video no longer matches its YouTube ID.",
                permanent=True,
            )
        return items[0]

    def mark_watched(self, rating_key):
        """Mark the video watched for the account belonging to the API token."""
        self.request(
            "GET",
            "/:/scrobble",
            params={
                "key": rating_key,
                "identifier": "com.plexapp.plugins.library",
            },
        )
