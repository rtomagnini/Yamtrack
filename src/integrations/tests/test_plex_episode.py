"""Contract tests for the read-only Plex episode client."""

# Pytest assertions and fake credentials for the mocked Plex server.
# ruff: noqa: D103, S101, S105, PLR2004

import json
from datetime import UTC, date, datetime
from io import StringIO
from unittest.mock import Mock, patch

import pytest
import requests
from django.core.management import call_command
from django.core.management.base import CommandError

from integrations.plex_library import PlexError, PlexLibraryClient


@pytest.fixture
def plex(settings):
    settings.PLEX_SERVER_URL = "http://plex:32400/"
    settings.PLEX_TOKEN = "private-token"
    with patch("integrations.plex_library.requests.request") as http:
        yield http


def response(*items):
    result = Mock(status_code=200)
    result.json.return_value = {"MediaContainer": {"Metadata": list(items)}}
    return result


def episode(**changes):
    return {
        "type": "episode",
        "ratingKey": "114269",
        "parentIndex": 21,
        "index": "57",
        "parentRatingKey": "222",
        "grandparentRatingKey": 333,
        "librarySectionID": 4,
        "grandparentTitle": "El Hormiguero",
        "title": "Luis Fonsi",
        "Guid": [{"id": "tmdb://99999"}],
        "summary": "Interview",
        "originallyAvailableAt": "2026-12-17",
        "addedAt": "1704067200",
        "duration": 2730000,
        "thumb": "/library/metadata/114269/thumb/123?X-Plex-Token=secret",
        "Media": [
            {
                "videoResolution": "1080",
                "Part": [
                    {"file": "/volume1/Series/El Hormiguero {tmdb-6809}/S21E57.mp4"},
                ],
            },
        ],
        **changes,
    }


def test_inspect_manual_episode(plex):
    plex.return_value = response(episode())
    output = StringIO()
    call_command("inspect_plex_episode", "114269", stdout=output)
    data = json.loads(output.getvalue())
    assert data == {
        "rating_key": "114269",
        "series_key": "333",
        "season_key": "222",
        "library_key": "4",
        "series_tmdb_id": "6809",
        "series_title": "El Hormiguero",
        "title": "Luis Fonsi",
        "season_number": 21,
        "episode_number": 57,
        "summary": "Interview",
        "runtime_minutes": 46,
        "duration_ms": 2730000,
        "resolution": "1080",
        "air_date": "2026-12-17",
        "added_at": "2024-01-01T00:00:00Z",
        "thumbnail": "/library/metadata/114269/thumb/123",
        "file_count": 1,
    }
    plex.assert_called_once_with(
        "GET",
        "http://plex:32400/library/metadata/114269",
        headers={"X-Plex-Token": "private-token", "Accept": "application/json"},
        params={"includeGuids": 1, "includeMedia": 1},
        timeout=(5, 15),
        allow_redirects=False,
    )


def test_show_lookup_and_split_files(plex):
    plex.side_effect = [
        response(
            episode(
                duration=None,
                parentIndex=0,
                grandparentTitle="",
                Media=[
                    {"Part": [{"duration": "90000"}, {"duration": 30000}]},
                    {"duration": 123400},
                ],
            ),
        ),
        response(
            {
                "type": "show",
                "ratingKey": "333",
                "title": "Show",
                "Guid": [{"id": "tmdb://42"}],
            },
        ),
    ]
    data = PlexLibraryClient().episode(114269)
    assert (data.series_tmdb_id, data.series_title, data.season_number) == (
        "42",
        "Show",
        0,
    )
    assert data.duration_ms == 120000
    assert plex.call_args.args[1].endswith("/library/metadata/333")
    assert data.air_date == date(2026, 12, 17)
    assert data.added_at == datetime(2024, 1, 1, tzinfo=UTC)


def test_unmatched_and_unanalysed_episode(plex):
    plex.return_value = response(
        episode(
            grandparentRatingKey=None,
            Media=None,
            duration=0,
            originallyAvailableAt="unknown",
            addedAt="invalid",
            thumb="https://elsewhere/cover.jpg",
        ),
    )
    data = PlexLibraryClient().episode(114269)
    assert (
        data.series_tmdb_id
        is data.thumbnail
        is data.runtime
        is data.air_date
        is data.added_at
        is None
    )
    assert data.files == ()
    plex.assert_called_once()


def test_series_guid_and_section_from_container(plex):
    result = response(episode(Media=[], Grandparent={"Guid": [{"id": "tmdb://123"}]}))
    payload = result.json.return_value["MediaContainer"]
    payload["Metadata"][0].pop("librarySectionID")
    payload["librarySectionID"] = 6
    plex.return_value = result
    data = PlexLibraryClient().episode("114269")
    assert data.series_tmdb_id == "123"
    assert data.library_key == "6"
    plex.assert_called_once()


def test_invalid_metadata_is_not_importable(plex):
    plex.side_effect = [response(), response(episode(), episode()), response(None)]
    for _ in range(3):
        with pytest.raises(PlexError):
            PlexLibraryClient().episode("114269")


def test_windows_tag_and_alternative_versions(plex):
    plex.return_value = response(
        episode(
            duration=None,
            Media=[
                {
                    "duration": "12001",
                    "Part": [{"file": r"D:\Shows\Show {TMDB-29}\S01E01.mp4"}],
                },
                {"duration": "180000"},
            ],
        ),
    )
    data = PlexLibraryClient().episode(114269)
    assert data.series_tmdb_id == "29"
    assert data.runtime == 1
    assert data.files[0] not in repr(data)


@pytest.mark.parametrize(
    "key", ["../1", "123?token", "0", -1, True, None, "\uff11\uff12"],
)
def test_invalid_key_never_reaches_plex(plex, key):
    with pytest.raises(PlexError):
        PlexLibraryClient().episode(key)
    plex.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "movie"},
        {"ratingKey": 1},
        {"index": None},
        {"parentIndex": -1},
        {"Media": [{"Part": [{"file": "/{tmdb-1}/a"}, {"file": "/{tmdb-2}/b"}]}]},
    ],
)
def test_reject_ambiguous_or_invalid_episode(plex, changes):
    plex.return_value = response(episode(**changes))
    with pytest.raises(PlexError):
        PlexLibraryClient().episode(114269)


def test_redacted_command_error(plex):
    plex.side_effect = requests.Timeout("private-token")
    with pytest.raises(CommandError, match="cannot connect") as error:
        call_command("inspect_plex_episode", "114269")
    assert "private-token" not in str(error.value)
