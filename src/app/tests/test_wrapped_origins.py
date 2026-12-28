from collections import Counter
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
import requests
from django.core.cache import cache
from django.urls import reverse

from app.models import Item, Movie
from app.providers.tmdb import wrapped_metadata
from app.wrapped import generate_wrapped
from app.wrapped_origins import _lookup, credit_leaders, summarize


def test_credits_distinct_titles_and_format_coverage():
    actor = {"name": "Guest", "id": 13}
    movie, show = ("movie", "1"), ("tv", "2")
    data = {
        movie: wrapped_metadata({"credits": {"cast": [actor, actor], "crew": [
            dict(actor, job="Director"), dict(actor, job="Producer", id=2),
        ]}}),
        show: wrapped_metadata({"credits": {"cast": [actor]}, "networks": [actor]}),
    }
    cast, directors, networks = credit_leaders([movie, show, ("movie", "3")], data)
    assert cast["rows"] == [{"name": "Guest", "count": 2}]
    assert (cast["covered"], cast["total"]) == (2, 3)
    assert directors["rows"] == [{"name": "Guest", "count": 1}]
    assert directors["total"] == 2
    assert networks["total"] == 1


def test_genre_weights_include_unknown_runtime_and_incomplete_history():
    current = {1: Counter({1: 120, 2: 60}), 2: Counter({1: 0}), 3: Counter({3: 50})}
    metadata = {
        1: wrapped_metadata({"genres": [{"name": "Drama"}, {"name": "Comedy"}],
                             "origin_country": ["BR", "ES", "ES"], "original_language": "pt"}),
        2: wrapped_metadata({"genres": [{"name": "Drama"}], "production_countries": [{"iso_3166_1": "ES"}]}),
        4: wrapped_metadata({"genres": [{"name": "Drama"}]}),
    }
    result = summarize(current, metadata, {4})
    assert result["total"] == 3
    assert result["coverage"] == {"countries": 2, "genres": 2, "languages": 1}
    assert result["countries"] == [{"code": "ES", "share": 75}, {"code": "BR", "share": 25}]
    assert result["languages"] == [{"code": "pt", "share": 100}]
    assert result["titles"][0] == {"name": "Drama", "value": "1.5", "share": 75}
    assert [r["value"] for r in result["time"]] == ["1h 30min", "1h 30min"]
    assert result["bubbles"][0]["months"][1]["time"] == "30min"
    assert result["discoveries"] == ["Comedy"]
    assert not summarize(current, metadata, {4, 5})["discoveries"]
    assert summarize(current, {}, set()) is None


def test_catalog_cache_and_provider_outage(settings):
    settings.TESTING = False
    settings.TMDB_API = "fixture"
    settings.TMDB_LANG = "test"
    key = "tmdb_tv_1219001"
    saved = "wrapped:origins:v2:test:" + key
    data = wrapped_metadata({"origin_country": ["BR"]})
    cache.set(key, {"wrapped_metadata": data})
    cache.set("tmdb_movie_1219002", {"genres": ["Drama"], "original_language": "en"})
    try:
        keys = [("tv", "1219001"), ("movie", "1219002"), ("movie", "1219003")]
        with patch("app.wrapped_origins.services.session.get", side_effect=requests.Timeout) as api:
            assert _lookup(keys) == {keys[0]: data, keys[1]: {"genres": ["Drama"]}}
            assert api.call_count == 1
        assert not cache.get(saved)
        with patch("app.wrapped_origins.services.session.get") as api:
            api.return_value.json.return_value = {"origin_country": ["BR"], "credits": {"cast": [
                {"name": "Actor", "id": 5},
            ]}}
            result = _lookup(keys[:1])
            assert api.call_args.kwargs["params"]["append_to_response"] == "credits"
            assert result[keys[0]]["actors"][0]["name"] == "Actor"
        cache.delete(key)
        assert _lookup(keys[:1]) == result
    finally:
        cache.delete_many([key, saved, "tmdb_movie_1219002"])


@pytest.mark.django_db
def test_manual_and_catalog_title_share_one_weight_and_snapshot(client, django_user_model):
    user = django_user_model.objects.create_user(username="traveler")
    for source, media_id in [("manual", "100"), ("tmdb", "314")]:
        item = Item.objects.create(source=source, media_type="movie", media_id=media_id,
                                   title="Film", runtime=90, tmdb_id="314")
        Movie.objects.bulk_create([Movie(user=user, item=item, end_date=datetime(2025, 3, 5, tzinfo=UTC))])
    data = {"countries": ["ES"], "language": "es", "genres": ["Drama"]}
    with patch("app.wrapped_origins._lookup", return_value={("movie", "314"): data}) as lookup:
        result = generate_wrapped(user, 2025).data["origins"]
    lookup.assert_called_once_with([("movie", "314")])
    assert result["total"] == 1
    assert result["time"][0]["value"] == "3h 00min"
    client.force_login(user)
    with patch("app.wrapped_origins._lookup", side_effect=AssertionError):
        page = client.get(reverse("wrapped_year", args=[2025]))
    assert b"Across borders" in page.content
    assert b"Your genres" in page.content
