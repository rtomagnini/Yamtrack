"""Personal metadata must survive syncs and consistently affect watch statistics."""

from datetime import date, time, timedelta
from unittest.mock import patch
from urllib.parse import quote

import pytest
from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from app import statistics
from app.forms import SeasonForm, TvForm, YoutubeForm
from app.metadata import display_metadata, runtime_expression
from app.models import TV, BasicMedia, Episode, Item, ItemMetadataOverride, Movie, Season
from app.providers import tmdb
from integrations.models import PlexEpisodeThumbnail
from users.models import MediaStatusChoices


pytestmark = pytest.mark.django_db


@pytest.fixture
def user():
    return get_user_model().objects.create_user(username="metadata-user")


@pytest.fixture
def movie_metadata():
    return {
        "source": "tmdb", "media_type": "movie", "media_id": "123",
        "title": "Original movie", "image": "https://example.com/original.jpg",
        "runtime": 90, "max_progress": 1, "details": {"runtime": "1h 30min"},
        "related": {},
    }


@pytest.fixture
def movie_item(movie_metadata):
    return Item.objects.create(**{
        key: movie_metadata[key]
        for key in ("source", "media_type", "media_id", "title", "image", "runtime")
    })


@pytest.fixture
def provider(movie_metadata):
    with patch("app.providers.services.get_media_metadata", return_value=movie_metadata) as mocked:
        yield mocked


def edit_url(media_type="movie", source="tmdb", media_id="123"):
    return reverse("metadata_edit", args=[source, media_type, media_id])


def test_movie_edit_is_personal_and_does_not_mutate_provider_cache(client, user, movie_item, movie_metadata, provider):
    client.force_login(user)
    response = client.post(edit_url(), {
        "title": "My movie", "image": "https://example.com/personal.jpg", "runtime": "125",
        "next": "/statistics",
    })
    assert response.status_code == 302
    assert response.url == "/statistics"
    correction = ItemMetadataOverride.objects.get(user=user, item=movie_item)
    assert (correction.title, correction.runtime) == ("My movie", 125)
    movie_item.refresh_from_db()
    assert (movie_item.title, movie_item.runtime) == ("Original movie", 90)
    effective = display_metadata(movie_metadata, user)
    assert effective["title"] == "My movie"
    assert effective["details"]["runtime"] == "125 min"
    assert movie_metadata["details"]["runtime"] == "1h 30min"
    other = get_user_model().objects.create_user(username="other-viewer")
    assert display_metadata(movie_metadata, other) == movie_metadata


def test_sync_updates_originals_without_overwriting_personal_fields(client, user, movie_item, movie_metadata, provider):
    ItemMetadataOverride.objects.create(user=user, item=movie_item, title="Personal", runtime=105)
    client.force_login(user)
    movie_metadata["title"] = "Fresh from TMDB"
    movie_metadata["image"] = "https://example.com/new.jpg"
    with patch("app.views.cache.ttl", return_value=0), patch.object(Item, "fetch_releases"):
        response = client.post(reverse("sync_metadata", args=["tmdb", "movie", "123"]), {"next": "/"})
    assert response.status_code == 302
    movie_item.refresh_from_db()
    assert movie_item.title == "Fresh from TMDB"
    effective = display_metadata(movie_item, user)
    assert effective.title == "Personal"
    assert effective.runtime == 105
    assert effective.image == "https://example.com/new.jpg"


def test_untracked_episode_can_be_corrected_before_tracking(client, user, provider):
    provider.return_value = {
        "title": "Series", "episode_title": "Pilot", "image": "https://example.com/episode.jpg", "runtime": 42,
    }
    client.force_login(user)
    response = client.post(edit_url("episode") + "?season_number=0&episode_number=1", {
        "title": "Special pilot", "image": "", "runtime": "55",
    })
    assert response.status_code == 302
    item = Item.objects.get(media_type="episode", season_number=0, episode_number=1)
    assert item.title == "Pilot"
    assert item.runtime == 42
    assert ItemMetadataOverride.objects.get(user=user, item=item).runtime == 55
    assert not Episode.objects.exists()


def test_plex_episode_retains_local_thumbnail_and_personal_air_date(client, user, settings):
    fields = {"source": "manual", "media_id": "94", "title": "Show"}
    tv = Item.objects.create(media_type="tv", **fields)
    show = TV.objects.bulk_create([TV(user=user, item=tv)])[0]
    season_item = Item.objects.create(media_type="season", season_number=1, **fields)
    season = Season.objects.bulk_create([
        Season(user=user, related_tv=show, item=season_item, status="In progress"),
    ])[0]
    episode = Item.objects.create(
        media_type="episode", season_number=1, episode_number=348, runtime=31,
        air_date=date(2025, 1, 1), image=settings.IMG_NONE, **fields,
    )
    thumb = PlexEpisodeThumbnail.objects.create(item=episode, jpeg=b"jpeg", source_hash="a" * 64)
    path = reverse("plex_thumbnail", args=[thumb.version])
    url = edit_url("episode", "manual", "94") + "?season_number=1&episode_number=348"
    client.force_login(user)
    page = client.get(url)
    assert page.context["form"]["image"].value() == ""
    assert path.encode() in page.content
    assert b'type="date" name="air_date" value="2025-01-01"' in page.content
    tomorrow = timezone.localdate() + timedelta(days=1)
    payload = {"title": "Renamed", "runtime": 32, "image": "", "air_date": tomorrow.isoformat()}
    assert client.post(url, payload).status_code == 302
    episode.refresh_from_db()
    assert episode.image == settings.IMG_NONE
    assert episode.air_date == date(2025, 1, 1)
    correction = ItemMetadataOverride.objects.get(item=episode, user=user)
    assert (correction.image, correction.air_date, correction.runtime) == (None, tomorrow, 32)
    season.item.prefetched_events = []
    BasicMedia.objects.annotate_max_progress([season], "season", local_seasons=True)
    assert season.pending_episode_numbers == []
    assert season.next_event.content_number == 348
    episode.air_date = date(2025, 2, 1)
    episode.save(update_fields=["air_date"])
    assert display_metadata(episode, user).air_date == tomorrow
    assert display_metadata(episode, get_user_model().objects.create_user(username="other")).air_date == episode.air_date
    assert client.get(url).context["form"]["air_date"].value() == tomorrow
    assert client.post(url, {**payload, "air_date": "2025-02-31"}).status_code == 200
    assert client.post(url, {**payload, "image": path, "air_date": ""}).status_code == 302
    correction.refresh_from_db()
    assert correction.air_date is None and correction.image is None
    BasicMedia.objects.annotate_max_progress([season], "season", local_seasons=True)
    assert season.pending_episode_numbers == [348]
    assert not Episode.objects.exists()
    assert client.post(url, {**payload, "image": "https://example.com/image.jpg"}).status_code == 302
    assert client.get(url).context["form"]["image"].value() == "https://example.com/image.jpg"
    assert client.post(url, {"action": "reset"}).status_code == 302
    assert client.get(url).context["original"]["image"] == path
    assert not ItemMetadataOverride.objects.exists()


def test_tmdb_episode_dates_use_iso_and_do_not_affect_movies(client, user, provider):
    client.force_login(user)
    assert "air_date" not in client.get(edit_url()).context["form"].fields
    provider.return_value = {"title": "Show", "episode_title": "Pilot", "air_date": "2025-01-01"}
    url = edit_url("episode") + "?season_number=1&episode_number=1"
    assert client.post(url, {"air_date": "2025-01-01"}).status_code == 302
    assert not ItemMetadataOverride.objects.exists()
    assert client.post(url, {"air_date": "2025-02-02"}).status_code == 302
    item = Item.objects.get(media_type="episode")
    assert item.air_date == date(2025, 1, 1)
    source = {"source": "tmdb", "media_id": "123", "media_type": "episode",
              "episode_number": 1, "season_number": 1, "air_date": "2025-01-01"}
    assert display_metadata(source, user)["air_date"] == "2025-02-02"
    assert source["air_date"] == "2025-01-01"


def test_unchanged_fields_follow_provider_and_blank_fields_restore(client, user, movie_item, provider):
    client.force_login(user)
    client.post(edit_url(), {"title": "Personal", "image": movie_item.image, "runtime": "90"})
    correction = ItemMetadataOverride.objects.get(user=user, item=movie_item)
    assert correction.title == "Personal"
    assert correction.image is None
    assert correction.runtime is None
    client.post(edit_url(), {"title": "", "image": "", "runtime": ""})
    assert not ItemMetadataOverride.objects.exists()


def test_reset_preserves_original_item_and_tracking(client, user, movie_item, provider):
    Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="Planning")])
    ItemMetadataOverride.objects.create(user=user, item=movie_item, runtime=130)
    client.force_login(user)
    response = client.post(edit_url(), {"action": "reset", "next": "/statistics"})
    assert response.url == "/statistics"
    assert not ItemMetadataOverride.objects.exists()
    assert Movie.objects.filter(user=user, item=movie_item).exists()
    movie_item.refresh_from_db()
    assert movie_item.runtime == 90


def test_accepting_provider_runtime_fills_missing_catalog_duration(client, user, movie_item, provider):
    Item.objects.filter(pk=movie_item.pk).update(runtime=None)
    client.force_login(user)
    response = client.post(edit_url(), {
        "title": movie_item.title, "image": movie_item.image, "runtime": "90",
    })
    assert response.status_code == 302
    movie_item.refresh_from_db()
    assert movie_item.runtime == 90
    assert not ItemMetadataOverride.objects.exists()


@pytest.mark.parametrize("payload", [{"runtime": "-1"}, {"runtime": "0"}, {"image": "ftp://example.com/cover.jpg"}])
def test_invalid_values_are_rejected(client, user, movie_item, provider, payload):
    client.force_login(user)
    response = client.post(edit_url(), payload)
    assert response.status_code == 200
    assert response.context["form"].errors
    assert not ItemMetadataOverride.objects.exists()


def test_edit_requires_login_and_rejects_unsafe_redirect(client, user, provider):
    assert client.get(edit_url()).status_code == 302
    client.force_login(user)
    response = client.post(edit_url(), {"title": "Corrected", "next": "https://other.example/"})
    assert response.url == reverse("home")
    assert client.get(edit_url("tv")).status_code == 404
    assert client.get(edit_url("episode") + "?season_number=-1&episode_number=0").status_code == 404


def test_manual_movie_of_another_user_cannot_be_edited(client, user):
    Item.objects.create(source="manual", media_type="movie", media_id="7", title="Private", image="https://example.com/a.jpg")
    client.force_login(user)
    assert client.post(edit_url(source="manual", media_id="7"), {"title": "Other"}).status_code == 404


def test_statistics_use_runtime_even_when_catalog_runtime_is_missing(user, movie_item):
    now = timezone.now()
    Item.objects.filter(pk=movie_item.pk).update(runtime=None)
    Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="Completed", end_date=now)])
    ItemMetadataOverride.objects.create(user=user, item=movie_item, runtime=120, title="Corrected movie")
    series = statistics.get_watch_time_timeseries(user, now, now)
    assert sum(series["datasets"][0]["data"]) == 120
    assert statistics.calculate_day_of_week_stats(user, None, None)[1] == 100
    user_media, _, _, minutes = statistics.get_user_media(user, None, None)
    assert minutes == 120
    pie = statistics.get_watch_time_distribution_pie_chart_data(user_media, user)
    assert sum(pie["datasets"][0]["data"]) == 120
    timeline = statistics.get_timeline(user_media, user=user)
    entry = next(iter(timeline.values()))[0]
    assert entry.runtime == 120
    assert entry.item.title == "Corrected movie"


def test_episode_runtime_is_scoped_to_user_and_specific_episode(user):
    tv_item = Item.objects.create(source="manual", media_type="tv", media_id="9", title="Series")
    tv = TV(user=user, item=tv_item, status="In progress")
    TV.objects.bulk_create([tv])
    season_item = Item.objects.create(source="manual", media_type="season", media_id="9", title="Series", season_number=1)
    season = Season(user=user, item=season_item, related_tv=tv, status="In progress")
    Season.objects.bulk_create([season])
    item = Item.objects.create(source="manual", media_type="episode", media_id="9", title="Pilot", season_number=1, episode_number=1)
    Episode.objects.bulk_create([Episode(related_season=season, item=item, end_date=timezone.now())])
    ItemMetadataOverride.objects.create(user=user, item=item, runtime=45)
    episodes = Episode.objects.filter(related_season__user=user)
    assert episodes.aggregate(total=Sum(runtime_expression(user)))["total"] == 45
    other = get_user_model().objects.create_user(username="another")
    assert episodes.aggregate(total=Sum(runtime_expression(other)))["total"] is None
    series = statistics.get_watch_time_timeseries(user, None, None)
    assert sum(series["datasets"][0]["data"]) == 45


def test_movie_list_search_and_order_use_corrected_title(user, movie_item):
    Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="Planning")])
    ItemMetadataOverride.objects.create(user=user, item=movie_item, title="My correction")
    rows = BasicMedia.objects.get_media_list(user, "movie", MediaStatusChoices.ALL, "title", search="correction")
    assert [row.item_id for row in rows] == [movie_item.pk]


def test_movie_detail_and_form_render_corrected_values(client, user, movie_item, provider):
    movie, = Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="Planning")])
    ItemMetadataOverride.objects.create(user=user, item=movie_item, title="Custom title", image="https://example.com/custom.jpg", runtime=100)
    client.force_login(user)
    details_url = reverse("media_details", args=["tmdb", "movie", "123", "original"])
    response = client.get(details_url)
    assert response.status_code == 200
    assert response.context["media"]["title"] == "Custom title"
    assert b"Edit tracking" in response.content
    assert b"Edit metadata" not in response.content
    response = client.get(reverse("track_modal", args=["tmdb", "movie", "123"]), {
        "return_url": details_url, "instance_id": movie.pk,
    })
    assert response.status_code == 200
    assert response.context["metadata_form"]["runtime"].value() == 100
    response = client.get(edit_url())
    assert response.status_code == 200
    assert response.context["form"]["runtime"].value() == 100
    assert b"Restore original values" in response.content


def test_movie_tracking_saves_and_restores_personal_metadata(client, user, movie_item, provider):
    movie, = Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="Planning")])
    client.force_login(user)
    data = {
        "instance_id": movie.pk, "media_type": "movie", "source": "tmdb",
        "media_id": "123", "status": "Planning", "score": "8",
        "metadata-title": "Custom title", "metadata-image": "https://example.com/custom.jpg",
        "metadata-runtime": "105",
    }
    url = reverse("media_save") + "?next=/"
    assert client.post(url, {**data, "metadata-runtime": "-1"}).status_code == 302
    movie.refresh_from_db()
    assert movie.score is None
    assert not ItemMetadataOverride.objects.filter(user=user, item=movie_item).exists()

    assert client.post(url, data).status_code == 302
    movie.refresh_from_db()
    assert movie.score == 8
    correction = ItemMetadataOverride.objects.get(user=user, item=movie_item)
    assert (correction.title, correction.image, correction.runtime) == (
        "Custom title", "https://example.com/custom.jpg", 105,
    )

    assert client.post(url, {**data, "metadata-title": "", "metadata-image": "", "metadata-runtime": ""}).status_code == 302
    assert not ItemMetadataOverride.objects.filter(user=user, item=movie_item).exists()
    movie_item.refresh_from_db()
    assert (movie_item.title, movie_item.runtime) == ("Original movie", 90)


def test_movie_grid_table_and_home_render_personal_metadata(client, user, movie_item, provider):
    Movie.objects.bulk_create([Movie(user=user, item=movie_item, status="In progress")])
    ItemMetadataOverride.objects.create(user=user, item=movie_item, title="My visible title", image="https://example.com/custom.jpg")
    client.force_login(user)
    for layout in ("grid", "table"):
        response = client.get(reverse("medialist", args=["movie"]), {"layout": layout, "status": "All"})
        assert response.status_code == 200
        assert b"My visible title" in response.content
        assert b"https://example.com/custom.jpg" in response.content
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert b"My visible title" in response.content


def test_season_cards_use_corrected_episode_metadata_without_mutating_provider(client, user, provider):
    item = Item.objects.create(source="tmdb", media_type="episode", media_id="123", season_number=1, episode_number=1, title="Pilot", image="https://example.com/base.jpg")
    ItemMetadataOverride.objects.create(user=user, item=item, title="Corrected pilot", image="https://example.com/custom.jpg", runtime=55)
    episode = dict(source="tmdb", media_type="episode", media_id="123", season_number=1, episode_number=1, title="Pilot", image=item.image, runtime=42)
    season = dict(source="tmdb", media_type="season", media_id="123", season_number=1, title="Series", season_title="Season 1", image=item.image, episodes=[])
    provider.return_value = {"season/1": season}
    client.force_login(user)
    with patch("app.providers.tmdb.process_episodes", return_value=[episode]):
        response = client.get(reverse("season_details", args=["tmdb", "123", "series", 1]))
    assert response.status_code == 200
    assert b"Corrected pilot" in response.content
    assert b"55 min" in response.content
    assert b"Edit metadata" in response.content
    assert episode["title"] == "Pilot"
    assert season["episodes"] == []


def test_tmdb_episode_cards_use_numeric_minutes():
    season = {
        "media_id": "123", "season_number": 1,
        "episodes": [{"episode_number": 1, "name": "Pilot", "runtime": 77,
                      "air_date": "2026-01-01", "still_path": None, "overview": ""}],
    }
    with patch("app.providers.tmdb.fetch_season_multilingual", return_value={}):
        episodes = tmdb.process_episodes(season, [])
    assert episodes[0]["runtime"] == 77


@pytest.fixture(params=["tmdb", "manual"])
def poster_season(user, request):
    source = request.param
    tv_item = Item.objects.create(source=source, media_type="tv", media_id="123", title="Series")
    tv = TV(user=user, item=tv_item, status="Planning")
    TV.objects.bulk_create([tv])
    item = Item.objects.create(
        source=source, media_type="season", media_id="123", season_number=0,
        title="Series", image="https://example.com/original-season.jpg",
    )
    season = Season(user=user, item=item, related_tv=tv, status="Planning")
    Season.objects.bulk_create([season])
    return season


def poster_payload(season, **changes):
    return {
        "instance_id": str(season.pk), "media_type": "season",
        "source": season.item.source, "media_id": season.item.media_id,
        "season_number": season.item.season_number, "status": "Planning", "notes": "",
        **changes,
    }


def test_season_tracking_saves_broadcast_time_and_handles_tmdb_id(client, user, poster_season):
    season = poster_season
    item = season.item
    client.force_login(user)
    url = reverse("track_modal", args=[item.source, "season", item.media_id, 0])
    form = client.get(url, {"return_url": "/", "instance_id": season.pk}).context["form"]
    assert form.fields["tmdb_id"].disabled == (item.source == "tmdb")
    assert form["tmdb_id"].value() == (item.media_id if item.source == "tmdb" else None)
    assert form["broadcast_time"].value() is None

    save = reverse("media_save")
    assert client.post(save, poster_payload(season, tmdb_id="456", broadcast_time="20:30")).status_code == 302
    season.refresh_from_db()
    assert season.broadcast_time == time(20, 30)
    assert season.item.tmdb_id == ("456" if item.source == "manual" else None)
    form = client.get(url, {"return_url": "/", "instance_id": season.pk}).context["form"]
    assert form["broadcast_time"].value() == time(20, 30)

    client.post(save, poster_payload(season))
    season.refresh_from_db()
    assert season.broadcast_time == time(20, 30)
    client.post(save, poster_payload(season, tmdb_id="", broadcast_time=""))
    season.refresh_from_db()
    assert season.broadcast_time is None
    assert season.item.tmdb_id is None


@pytest.mark.parametrize(("media_type", "model"), [("tv", TV), ("movie", Movie)])
def test_manual_tracking_saves_tmdb_id(client, user, media_type, model):
    item = Item.objects.create(source="manual", media_type=media_type, media_id="7", title="Manual entry")
    tracked, = model.objects.bulk_create([model(user=user, item=item, status="Planning")])
    client.force_login(user)
    url = reverse("track_modal", args=["manual", media_type, "7"])
    form = client.get(url, {"return_url": "/", "instance_id": tracked.pk}).context["form"]
    assert not form.fields["tmdb_id"].disabled
    assert "broadcast_time" not in form.fields

    data = {
        "instance_id": tracked.pk, "source": "manual", "media_type": media_type,
        "media_id": "7", "status": "Planning",
    }
    client.post(reverse("media_save"), {**data, "tmdb_id": "not-an-id"})
    item.refresh_from_db()
    assert item.tmdb_id is None
    client.post(reverse("media_save"), {**data, "tmdb_id": "12345"})
    item.refresh_from_db()
    assert item.tmdb_id == "12345"


def test_season_tracking_modal_saves_personal_poster_and_status(client, user, poster_season):
    season = poster_season
    client.force_login(user)
    response = client.get(reverse("track_modal", args=[season.item.source, "season", "123", 0]), {
        "return_url": "/", "instance_id": season.pk,
    })
    assert response.status_code == 200
    assert b"Season poster URL" in response.content
    assert b"Poster preview" in response.content
    assert response.context["form"]["poster_url"].value() == ""
    assert response.context["original_poster"] == season.item.image
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), poster_payload(
            season, status="Paused", poster_url="https://example.com/my-season.jpg",
        ))
    assert response.status_code == 302
    season.refresh_from_db()
    assert season.status == "Paused"
    correction = ItemMetadataOverride.objects.get(user=user, item=season.item)
    assert correction.image == "https://example.com/my-season.jpg"
    assert season.item.image == "https://example.com/original-season.jpg"
    other = get_user_model().objects.create_user(username="other-season-viewer")
    assert display_metadata(season.item, other).image == season.item.image
    response = client.get(reverse("track_modal", args=[season.item.source, "season", "123", 0]), {
        "return_url": "/", "instance_id": season.pk,
    })
    assert response.context["form"]["poster_url"].value() == correction.image


@pytest.mark.parametrize("return_field", ["return_url", "next"])
def test_sync_metadata_keeps_season_filters_in_redirect(client, user, provider, return_field):
    client.force_login(user)
    season_page = reverse("season_details", args=["tmdb", "31342", "a-fazenda", 18])
    destination = season_page + "?sort=desc&filter=unwatched"
    metadata = {
        "source": "tmdb", "media_type": "season", "media_id": "31342",
        "season_number": 18, "title": "A Fazenda", "season_title": "Season 18",
        "image": "https://example.com/season.jpg", "episodes": [],
    }

    with patch("app.views.tmdb.process_episodes", return_value=[]):
        provider.return_value = {"season/18": metadata}
        page = client.get(destination)
        assert page.status_code == 200
        assert f'name="return_url" value="{season_page}?sort=desc&amp;filter=unwatched"'.encode() in page.content

        provider.return_value = metadata
        encoded = quote(destination) if return_field == "next" else destination
        with patch("app.views.cache.ttl", return_value=0), patch.object(Item, "fetch_releases"):
            response = client.post(
                reverse("sync_metadata", args=["tmdb", "season", "31342", 18]),
                {return_field: encoded},
                HTTP_HX_REQUEST="true",
            )
        assert response.status_code == 204
        assert response["HX-Redirect"] == destination
        provider.return_value = {"season/18": metadata}
        redirected = client.get(response["HX-Redirect"])
        assert redirected.status_code == 200
        assert redirected.context["current_sort"] == "desc"
        assert redirected.context["current_filter"] == "unwatched"


def test_missing_season_artwork_inherits_personal_series_poster(
    client, user, poster_season, provider, settings,
):
    item = poster_season.item
    item.image = settings.IMG_NONE
    item.save(update_fields=["image"])
    series = poster_season.related_tv.item
    personal = "https://example.com/my-series.jpg"
    ItemMetadataOverride.objects.create(user=user, item=series, image=personal)
    season = {
        "source": item.source, "media_type": "season", "media_id": "123", "season_number": 0,
        "title": "Series", "season_title": "Specials", "image": settings.IMG_NONE, "episodes": [],
    }
    provider.return_value = {
        "source": item.source, "media_type": "tv", "media_id": "123", "title": "Series",
        "image": "https://example.com/series.jpg", "related": {"seasons": [season]}, "season/0": season,
    }
    client.force_login(user)
    response = client.get(reverse("media_details", args=[item.source, "tv", "123", "series"]))
    assert f'data-src="{personal}"'.encode() in response.content
    with patch("app.views.tmdb.process_episodes", return_value=[]):
        response = client.get(reverse("season_details", args=[item.source, "123", "series", 0]))
    assert response.context["media"]["image"] == personal
    assert season["image"] == settings.IMG_NONE
    for layout in ("grid", "table"):
        page = client.get(reverse("medialist", args=["season"]), {"layout": layout, "status": "All"})
        assert personal.encode() in page.content
    modal = client.get(reverse("track_modal", args=[item.source, "season", "123", 0]), {
        "return_url": "/", "instance_id": poster_season.pk,
    })
    assert modal.context["original_poster"] == personal
    assert modal.context["form"]["poster_url"].value() == ""
    item.refresh_from_db()
    assert item.image == settings.IMG_NONE
    assert not ItemMetadataOverride.objects.filter(user=user, item=item).exists()


def test_season_poster_fallback_order(user, poster_season, django_assert_num_queries):
    item = poster_season.item
    series = poster_season.related_tv.item
    series.image = "https://example.com/catalog.jpg"
    series.save(update_fields=["image"])
    assert display_metadata(item, user).image == item.image
    item.image = ""
    with django_assert_num_queries(1):
        assert display_metadata(item, user).image == series.image
        assert display_metadata(item, user).image == series.image
    fresh = "https://example.com/current.jpg"
    assert display_metadata(item, user, series_image=fresh).image == fresh
    assert item.image == ""


def test_tracking_poster_survives_season_sync_and_renders_in_series_and_season(
    client, user, poster_season, provider,
):
    item = poster_season.item
    ItemMetadataOverride.objects.create(user=user, item=item, image="https://example.com/personal-season.jpg")
    metadata = {
        "source": item.source, "media_type": "season", "media_id": "123",
        "season_number": 0, "title": "Series", "season_title": "Specials",
        "image": "https://example.com/new-original.jpg", "episodes": [],
    }
    client.force_login(user)
    if item.source == "tmdb":
        provider.return_value = metadata
        with patch("app.views.cache.ttl", return_value=0), patch.object(Item, "fetch_releases"), patch(
            "app.views.tmdb.process_episodes", return_value=[],
        ):
            response = client.post(reverse("sync_metadata", args=["tmdb", "season", "123", 0]), {"next": "/"})
        assert response.status_code == 302
        item.refresh_from_db()
        assert item.image == metadata["image"]
    provider.return_value = {"season/0": metadata}
    with patch("app.views.tmdb.process_episodes", return_value=[]), patch("app.views.manual.process_episodes", return_value=[]):
        response = client.get(reverse("season_details", args=[item.source, "123", "series", 0]))
    assert response.status_code == 200
    assert response.context["media"]["image"] == "https://example.com/personal-season.jpg"
    assert metadata["image"] == "https://example.com/new-original.jpg"
    provider.return_value = {
        "source": item.source, "media_type": "tv", "media_id": "123", "title": "Series",
        "image": "https://example.com/tv.jpg", "related": {"seasons": [metadata]},
    }
    response = client.get(reverse("media_details", args=[item.source, "tv", "123", "series"]))
    assert response.status_code == 200
    assert b"https://example.com/personal-season.jpg" in response.content
    assert metadata["image"] == "https://example.com/new-original.jpg"


def test_blank_poster_restores_original_but_omitted_field_preserves_correction(client, user, poster_season):
    season = poster_season
    ItemMetadataOverride.objects.create(user=user, item=season.item, image="https://example.com/personal.jpg")
    client.force_login(user)
    with patch.object(Item, "fetch_releases"):
        client.post(reverse("media_save"), poster_payload(season))
        assert ItemMetadataOverride.objects.get(user=user, item=season.item).image == "https://example.com/personal.jpg"
        response = client.post(reverse("media_save"), poster_payload(season, poster_url=""))
    assert response.status_code == 302
    assert not ItemMetadataOverride.objects.filter(user=user, item=season.item).exists()
    assert Season.objects.filter(pk=season.pk).exists()


def test_invalid_poster_does_not_update_tracking(client, user, poster_season):
    client.force_login(user)
    response = client.post(reverse("media_save"), poster_payload(
        poster_season, status="Paused", poster_url="ftp://example.com/image.jpg",
    ))
    assert response.status_code == 302
    poster_season.refresh_from_db()
    assert poster_season.status == "Planning"
    assert not ItemMetadataOverride.objects.exists()


def test_untracked_season_can_set_poster_when_added(client, user, poster_season, provider):
    source = poster_season.item.source
    provider.return_value = {
        "source": source, "media_type": "season", "media_id": "123", "season_number": 2,
        "title": "Series", "image": "https://example.com/season-two.jpg", "episodes": [],
    }
    client.force_login(user)
    response = client.get(reverse("track_modal", args=[source, "season", "123", 2]), {"return_url": "/"})
    assert response.status_code == 200
    assert "poster_url" in response.context["form"].fields
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), poster_payload(
            poster_season, instance_id="", season_number=2, poster_url="https://example.com/custom-two.jpg",
        ))
    assert response.status_code == 302
    season = Season.objects.get(user=user, item__season_number=2)
    assert season.item.image == "https://example.com/season-two.jpg"
    assert ItemMetadataOverride.objects.get(user=user, item=season.item).image == "https://example.com/custom-two.jpg"


def test_youtube_seasons_do_not_offer_poster_editing():
    assert "poster_url" not in SeasonForm(initial={"source": "youtube"}).fields
    assert "poster_url" not in TvForm(initial={"source": "youtube"}).fields


def series_poster_payload(series, **changes):
    return {
        "instance_id": str(series.pk), "media_type": "tv", "source": series.item.source,
        "media_id": series.item.media_id, "status": "Planning", "notes": "", **changes,
    }


def test_manual_series_background_on_creation(client, user):
    client.force_login(user)
    background = "https://example.com/landscape.jpg"
    with patch.object(Item, "fetch_releases"):
        client.post(reverse("create_entry"), {
            "title": "Series", "media_type": "tv", "status": "Planning",
            "backdrop_url": background,
        })
    series = TV.objects.get(user=user)
    assert ItemMetadataOverride.objects.get(user=user, item=series.item).backdrop_url == background


@pytest.mark.parametrize("poster_season", ["manual"], indirect=True)
def test_manual_background_is_personal_and_inherited_by_seasons(client, user, poster_season):
    series = poster_season.related_tv
    client.force_login(user)
    background = "https://example.com/wide.jpg"
    poster = "https://example.com/portrait.jpg"
    save_url = reverse("media_save")
    with patch.object(Item, "fetch_releases"):
        client.post(save_url, series_poster_payload(series, backdrop_url=background, poster_url=poster))
    modal = client.get(reverse("track_modal", args=["manual", "tv", "123"]), {
        "return_url": "/", "instance_id": series.pk,
    })
    assert modal.content.count(b'name="backdrop_url"') == 1
    assert modal.context["form"]["backdrop_url"].value() == background
    urls = [
        reverse("media_details", args=["manual", "tv", "123", "series"]),
        reverse("season_details", args=["manual", "123", "series", 0]),
    ]
    for url in urls:
        assert b'class="detail-backdrop" alt="" src="https://example.com/wide.jpg"' in client.get(url).content
    with patch.object(Item, "fetch_releases"):
        client.post(save_url, series_poster_payload(series, poster_url=""))
        assert ItemMetadataOverride.objects.get(user=user, item=series.item).backdrop_url == background
        client.post(save_url, series_poster_payload(series, backdrop_url="", poster_url=poster))
    assert ItemMetadataOverride.objects.get(user=user, item=series.item).image == poster
    assert b'class="detail-backdrop"' not in client.get(urls[1]).content


def test_background_only_accepts_web_urls_for_manual_series():
    assert "backdrop_url" not in TvForm(initial={"source": "tmdb"}).fields
    form = TvForm({"status": "Planning", "backdrop_url": "ftp://example.com/wide.jpg"},
                  initial={"source": "manual"})
    assert "backdrop_url" in form.errors


def test_series_tracking_modal_edits_and_restores_poster(client, user, poster_season, provider):
    series = poster_season.related_tv
    Item.objects.filter(pk=series.item_id).update(image="https://example.com/original-series.jpg")
    series.item.refresh_from_db()
    client.force_login(user)
    url = reverse("track_modal", args=[series.item.source, "tv", "123"])
    response = client.get(url, {"return_url": "/", "instance_id": series.pk})
    assert response.status_code == 200
    assert b"Series poster URL" in response.content
    assert response.context["original_poster"] == series.item.image
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), series_poster_payload(
            series, status="Paused", poster_url="https://example.com/custom-series.jpg",
        ))
    assert response.status_code == 302
    series.refresh_from_db()
    assert series.status == "Paused"
    assert ItemMetadataOverride.objects.get(user=user, item=series.item).image == "https://example.com/custom-series.jpg"
    assert display_metadata(poster_season.item, user).image == poster_season.item.image
    response = client.get(url, {"return_url": "/", "instance_id": series.pk})
    assert response.context["form"]["poster_url"].value() == "https://example.com/custom-series.jpg"
    metadata = {
        "source": series.item.source, "media_type": "tv", "media_id": "123",
        "title": "Series", "image": "https://example.com/fresh-series.jpg", "related": {},
    }
    provider.return_value = metadata
    if series.item.source == "tmdb":
        with patch("app.views.cache.ttl", return_value=0), patch.object(Item, "fetch_releases"):
            response = client.post(reverse("sync_metadata", args=["tmdb", "tv", "123"]), {"next": "/"})
        assert response.status_code == 302
        series.item.refresh_from_db()
        assert series.item.image == metadata["image"]
    response = client.get(reverse("media_details", args=[series.item.source, "tv", "123", "series"]))
    assert response.status_code == 200
    assert response.context["media"]["image"] == "https://example.com/custom-series.jpg"
    assert metadata["image"] == "https://example.com/fresh-series.jpg"
    with patch.object(Item, "fetch_releases"):
        client.post(reverse("media_save"), series_poster_payload(series, status="Paused"))
        assert ItemMetadataOverride.objects.filter(user=user, item=series.item).exists()
        response = client.post(reverse("media_save"), series_poster_payload(series, status="Paused", poster_url=""))
    assert response.status_code == 302
    assert not ItemMetadataOverride.objects.filter(user=user, item=series.item).exists()
    assert TV.objects.filter(pk=series.pk).exists()


def test_series_tracking_rejects_invalid_poster(client, user, poster_season):
    series = poster_season.related_tv
    client.force_login(user)
    response = client.post(reverse("media_save"), series_poster_payload(
        series, status="Paused", poster_url="ftp://example.com/cover.jpg",
    ))
    assert response.status_code == 302
    series.refresh_from_db()
    assert series.status == "Planning"
    assert not ItemMetadataOverride.objects.exists()


@pytest.mark.parametrize("source", ["tmdb", "manual"])
def test_untracked_series_sets_poster_when_added(client, user, provider, source):
    provider.return_value = {
        "source": source, "media_type": "tv", "media_id": "321", "title": "New series",
        "image": "https://example.com/original-series.jpg", "related": {},
    }
    client.force_login(user)
    response = client.get(reverse("track_modal", args=[source, "tv", "321"]), {"return_url": "/"})
    assert response.status_code == 200
    assert "poster_url" in response.context["form"].fields
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), {
            "media_type": "tv", "source": source, "media_id": "321", "status": "Planning",
            "poster_url": "https://example.com/custom-series.jpg",
        })
    assert response.status_code == 302
    series = TV.objects.get(user=user, item__media_id="321")
    assert series.item.image == "https://example.com/original-series.jpg"
    assert ItemMetadataOverride.objects.get(user=user, item=series.item).image == "https://example.com/custom-series.jpg"


@pytest.fixture
def youtube_channel(user):
    item = Item.objects.create(
        source="youtube", media_type="youtube", media_id="55", title="Channel",
        image="https://example.com/original-logo.jpg",
    )
    channel = TV(user=user, item=item, status="In progress", notes="YouTube Channel ID: UCTestChannel")
    TV.objects.bulk_create([channel])
    season_item = Item.objects.create(
        source="youtube", media_type="season", media_id="55", season_number=2026, title="2026",
    )
    season = Season(user=user, item=season_item, related_tv=channel, status="In progress")
    Season.objects.bulk_create([season])
    Item.objects.create(
        source="youtube", media_type="episode", media_id="55", season_number=2026,
        episode_number=1, title="Video", air_date=timezone.now(), runtime=10,
    )
    return channel


def channel_logo_payload(channel, **changes):
    return {
        "instance_id": str(channel.pk), "media_type": "youtube", "source": "youtube",
        "media_id": channel.item.media_id, "status": channel.status, "notes": channel.notes,
        **changes,
    }


def test_youtube_timeline_opens_the_watched_video_on_its_channel_page(
    client, user, youtube_channel, provider,
):
    provider.return_value = {
        "source": "youtube", "media_type": "youtube", "media_id": "UCTestChannel",
        "title": "Channel", "image": youtube_channel.item.image,
    }
    season = youtube_channel.seasons.get()
    videos = Item.objects.bulk_create([
        Item(source="youtube", media_type="episode", media_id="55", season_number=2026,
             episode_number=number, title=f"Video {number}", air_date=date(2026, 1, 1))
        for number in range(2, 33)
    ])
    Episode.objects.bulk_create([
        Episode(item=video, related_season=season, end_date=timezone.now()) for video in videos
    ])
    video = videos[-1]
    client.force_login(user)
    response = client.get(reverse("statistics"))
    assert response.status_code == 200

    channel_url = reverse("youtube_channel_details", args=["youtube", "55", "video-32"])
    target = f"{channel_url}?filter=watched&year=2026&video={video.pk}#youtube-video-{video.pk}"
    assert response.content.count(target.replace("&", "&amp;").encode()) == 2

    response = client.get(target)
    assert response.status_code == 200
    assert response.context["episodes_page"].number == 2
    assert f'id="youtube-video-{video.pk}"'.encode() in response.content

    legacy = reverse("season_details", args=["youtube", "55", "video-32", 2026])
    response = client.get(legacy)
    assert response.url == f"{channel_url}?year=2026&filter=all"


def test_youtube_tracking_modal_saves_status_and_logo(client, user, youtube_channel, provider):
    channel = youtube_channel
    client.force_login(user)
    url = reverse("track_modal", args=["youtube", "youtube", "55"])
    response = client.get(url, {"return_url": "/", "instance_id": channel.pk})
    assert response.status_code == 200
    assert b"Channel logo URL" in response.content
    assert b"Channel logo preview" in response.content
    assert b"Restore original logo" in response.content
    assert response.context["original_poster"] == channel.item.image
    provider.assert_not_called()
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), channel_logo_payload(
            channel, status="Paused", poster_url="https://example.com/my-logo.jpg",
        ))
    assert response.status_code == 302
    channel.refresh_from_db()
    assert channel.status == "Paused"
    assert channel.item.image == "https://example.com/original-logo.jpg"
    assert ItemMetadataOverride.objects.get(user=user, item=channel.item).image == "https://example.com/my-logo.jpg"
    response = client.get(url, {"return_url": "/", "instance_id": channel.pk})
    assert response.context["form"]["poster_url"].value() == "https://example.com/my-logo.jpg"


@pytest.mark.parametrize("kind", ["youtube", "game"])
def test_personal_background_and_restore_provider(client, user, youtube_channel, provider, kind):
    client.force_login(user)
    if kind == "youtube":
        payload = channel_logo_payload(youtube_channel)
        details = reverse("youtube_channel_details", args=["youtube", "55", "channel"])
    else:
        payload = {"source": "igdb", "media_type": "game", "media_id": "42", "status": "Planning"}
        details = reverse("media_details", args=["igdb", "game", "42", "game"])
    original = "https://example.com/provider.jpg"
    custom = "https://example.com/personal.jpg"
    provider.return_value = {
        "source": payload["source"], "media_type": kind, "media_id": payload["media_id"],
        "title": "Title", "image": "https://example.com/logo.jpg", "backdrop_url": original,
        "details": {}, "related": {},
    }
    modal_url = reverse("track_modal", args=[payload["source"], kind, payload["media_id"]])
    with patch.object(Item, "fetch_releases"):
        client.post(reverse("media_save"), {**payload, "backdrop_url": custom})
        modal = client.get(modal_url, {"return_url": "/"})
        assert modal.content.count(b'name="backdrop_url"') == 1
        assert modal.context["form"]["backdrop_url"].value() == custom
        assert f'class="detail-backdrop" alt="" src="{custom}"'.encode() in client.get(details).content
        assert provider.return_value["backdrop_url"] == original
        payload["instance_id"] = modal.context["form"].instance.pk
        client.post(reverse("media_save"), {**payload, "backdrop_url": ""})
        assert f'class="detail-backdrop" alt="" src="{original}"'.encode() in client.get(details).content


def test_youtube_logo_survives_provider_refresh_and_renders_in_all_views(
    client, user, youtube_channel, provider,
):
    channel = youtube_channel
    video = Item.objects.get(source="youtube", media_type="episode", media_id=channel.item.media_id)
    Item.objects.filter(pk=video.pk).update(youtube_video_id="jNQXAC9IVRw")
    comments_url = reverse("youtube_comments", args=[video.pk])
    ItemMetadataOverride.objects.create(user=user, item=channel.item, image="https://example.com/custom-logo.jpg")
    Item.objects.filter(pk=channel.item_id).update(image="https://example.com/new-logo.jpg")
    original = {
        "source": "youtube", "media_type": "youtube", "media_id": "UCTestChannel",
        "title": "Channel", "image": "https://example.com/new-logo.jpg", "videos": [],
    }
    provider.return_value = original
    client.force_login(user)
    channel_url = reverse("youtube_channel_details", args=["youtube", "55", "channel"])
    response = client.get(channel_url)
    assert response.status_code == 200
    assert response.context["media"]["image"] == "https://example.com/custom-logo.jpg"
    assert response.context["media"]["media_id"] == "55"
    assert b"fixed inset-0 bg-black/50" in response.content
    assert b'hx-get="/track_modal/youtube/youtube/55"' in response.content
    assert f'data-youtube-comments-url="{comments_url}"'.encode() in response.content
    assert b'href="https://www.youtube.com/watch?v=jNQXAC9IVRw"' in response.content
    assert original["media_id"] == "UCTestChannel"
    assert original["image"] == "https://example.com/new-logo.jpg"
    assert "episodes" not in original
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert b"https://example.com/custom-logo.jpg" in response.content
    for layout in ("grid", "table"):
        response = client.get(reverse("youtubes"), {"layout": layout})
        assert response.status_code == 200
        assert b"https://example.com/custom-logo.jpg" in response.content
        assert f'href="{channel_url}"'.encode() in response.content
        assert b'aria-label="Open channel: Channel"' in response.content
    with patch("integrations.youtube_watched.queue_watched"):
        response = client.post(
            reverse("episode_save"),
            {
                "source": "youtube", "media_id": "55", "season_number": 2026,
                "episode_number": 1, "end_date": timezone.localdate().isoformat(),
            },
            HTTP_HX_REQUEST="true",
        )
    assert response.status_code == 200
    assert b"https://example.com/custom-logo.jpg" in response.content
    assert f'href="{channel_url}"'.encode() in response.content
    assert f'data-youtube-comments-url="{comments_url}"'.encode() in response.content
    other = get_user_model().objects.create_user(username="other-channel-viewer")
    client.force_login(other)
    response = client.get(reverse("youtubes"), {"status": "all"})
    assert b"https://example.com/custom-logo.jpg" not in response.content


@pytest.mark.parametrize("channel_form", [False, True], ids=["quick-action", "channel-form"])
def test_youtube_watch_without_date_records_when_button_is_pressed(
    client, user, youtube_channel, provider, channel_form,
):
    client.force_login(user)
    opened_at = timezone.now().replace(hour=23, minute=55, second=0, microsecond=0)
    clicked_at = opened_at + timedelta(minutes=10, seconds=17)
    provider.return_value = {
        "source": "youtube", "media_type": "youtube", "media_id": "UCTestChannel",
        "title": "Channel", "image": youtube_channel.item.image,
    }

    with patch("django.utils.timezone.now", return_value=opened_at):
        if channel_form:
            response = client.get(reverse("youtube_channel_details", args=["youtube", "55", "channel"]))
        else:
            response = client.get(reverse("youtubes"))
    assert response.status_code == 200
    payload = {
        "source": "youtube", "media_id": "55", "season_number": 2026,
        "episode_number": 1,
    }
    if channel_form:
        assert b"inputDateTime: ''" in response.content
        payload["end_date"] = ""
    else:
        assert b'title="Mark as watched"' in response.content
        assert b'"end_date":' not in response.content

    with (
        patch("django.utils.timezone.now", return_value=clicked_at),
        patch("integrations.youtube_watched.queue_watched"),
    ):
        response = client.post(
            reverse("episode_save"),
            payload,
            **({} if channel_form else {"HTTP_HX_REQUEST": "true"}),
        )
    assert response.status_code == (302 if channel_form else 200)
    assert Episode.objects.get(related_season__related_tv=youtube_channel).end_date == clicked_at


def test_youtube_restore_logo_preserves_channel_and_videos(client, user, youtube_channel):
    channel = youtube_channel
    ItemMetadataOverride.objects.create(user=user, item=channel.item, image="https://example.com/custom-logo.jpg")
    client.force_login(user)
    with patch.object(Item, "fetch_releases"):
        client.post(reverse("media_save"), channel_logo_payload(channel))
        assert ItemMetadataOverride.objects.filter(user=user, item=channel.item).exists()
        response = client.post(reverse("media_save"), channel_logo_payload(channel, poster_url=""))
    assert response.status_code == 302
    assert not ItemMetadataOverride.objects.filter(user=user, item=channel.item).exists()
    assert TV.objects.filter(pk=channel.pk).exists()
    assert Item.objects.filter(source="youtube", media_type="episode", media_id="55").count() == 1


def test_youtube_invalid_logo_and_other_user_cannot_change_channel(client, user, youtube_channel):
    channel = youtube_channel
    client.force_login(user)
    response = client.post(reverse("media_save"), channel_logo_payload(
        channel, status="Paused", poster_url="ftp://example.com/image.jpg",
    ))
    assert response.status_code == 302
    channel.refresh_from_db()
    assert channel.status == "In progress"
    assert not ItemMetadataOverride.objects.exists()
    other = get_user_model().objects.create_user(username="not-channel-owner")
    client.force_login(other)
    response = client.post(reverse("media_save"), channel_logo_payload(
        channel, poster_url="https://example.com/forbidden.jpg",
    ))
    assert response.status_code == 404
    assert not ItemMetadataOverride.objects.exists()


def test_youtube_new_channel_tracking_with_logo_uses_tv_model(client, user, provider):
    provider.return_value = {
        "source": "youtube", "media_type": "youtube", "media_id": "UCNewChannel",
        "title": "New channel", "image": "https://example.com/api-logo.jpg",
    }
    client.force_login(user)
    response = client.get(reverse("track_modal", args=["youtube", "youtube", "UCNewChannel"]), {"return_url": "/"})
    assert response.status_code == 200
    assert isinstance(response.context["form"], YoutubeForm)
    assert "poster_url" in response.context["form"].fields
    with patch.object(Item, "fetch_releases"):
        response = client.post(reverse("media_save"), {
            "media_type": "youtube", "source": "youtube", "media_id": "UCNewChannel",
            "status": "Planning", "poster_url": "https://example.com/custom-logo.jpg",
        })
    assert response.status_code == 302
    channel = TV.objects.get(user=user, item__media_id="UCNewChannel")
    assert channel.item.media_type == "youtube"
    assert ItemMetadataOverride.objects.get(user=user, item=channel.item).image == "https://example.com/custom-logo.jpg"
