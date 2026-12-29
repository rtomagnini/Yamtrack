from collections import Counter
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from app.models import (
    TV,
    AnnualWrapped,
    Book,
    BookSession,
    Comic,
    ComicSession,
    Episode,
    Game,
    GameSession,
    Item,
    ItemMetadataOverride,
    Manga,
    MangaSession,
    Movie,
    Season,
    Status,
)
from app.providers.youtube import video_categories
from app.tasks import queue_annual_wrapped
from app.views_wrapped import _card_favorites, _chapters, _closing_line, _discovery_chapter, _monthly_chart, _time_breakdown
from app.wrapped import generate_wrapped, recap_version
from app.wrapped_comparison import annual_comparison, time_highlights
from app.wrapped_eras import QuarterlyActivity
from app.wrapped_evolution import compare_leaders
from app.wrapped_habits import activity_records, build_habits, streak_calendar
from app.wrapped_records import busiest_day, measures, perfect_day, personal_bests
from app.wrapped_personality import personality
from app.wrapped_obsessions import Peaks
from app.wrapped_series import Screening, _marathons, _runs
from events.models import Event
from integrations.models import SpotifyListen
from users.models import ProfilePhoto

pytestmark = pytest.mark.django_db

MADRID = ZoneInfo("Europe/Madrid")
CUTOFF = datetime(2027, 1, 1, tzinfo=MADRID)


def test_new_year_release_and_full_year_comparison(client, django_user_model):
    user = django_user_model.objects.create_user(username="january", date_joined=CUTOFF - timedelta(days=700))
    client.force_login(user)
    item = Item.objects.create(source="igdb", media_type="game", media_id="1", title="Game")
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    GameSession.objects.bulk_create([
        GameSession(game=game, minutes=10, session_date=datetime(year, 12, day, 23, 59, tzinfo=MADRID))
        for year in (2025, 2026) for day in (28, 29, 31)
    ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF - timedelta(seconds=1)):
        page = client.get(reverse("wrapped"))
        assert page.context["year"] == 2026
        assert b"1 January 2027" in page.content
        with pytest.raises(ValueError):
            generate_wrapped(user, 2026)
        with patch("app.tasks.generate_annual_wrapped.delay") as enqueue:
            queue_annual_wrapped()
            enqueue.assert_called_once_with(user.pk, 2025)
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        assert b"Almost ready" in client.get(reverse("wrapped")).content
        recap = generate_wrapped(user, 2026)
        assert recap.data["activity_count"] == 3
        assert recap.data["comparison"]["previous_year"] == 2025
        assert recap.data["comparison"]["through"] == "Dec 31"
        assert recap.data["comparison"]["rows"][0]["change"] == "0%"
        assert client.get(reverse("wrapped")).context["recap"] == recap
        assert client.get(reverse("statistics")).context["wrapped_year"] == 2026


def test_comparison_uses_same_local_cutoff_and_units(client, django_user_model):
    user = django_user_model.objects.create_user(username="comparison")
    other = django_user_model.objects.create_user(username="other")
    item = Item.objects.create(
        source="igdb", media_type="game", media_id="1", title="Game"
    )
    game, unrelated = Game.objects.bulk_create(
        [Game(user=u, item=item) for u in (user, other)]
    )
    end = datetime(2026, 7, 9, 15, 30, tzinfo=MADRID)
    last = end.replace(year=2025)
    with timezone.override(MADRID):
        assert annual_comparison(user, end, {}, 3) is None
    GameSession.objects.bulk_create(
        [
            GameSession(
                game=game, minutes=minutes, session_date=stop - timedelta(days=i)
            )
            for stop, minutes in [(end, 30), (last, 20)]
            for i in [1, 2, 3]
        ]
        + [
            GameSession(game=game, minutes=999, session_date=last),
            GameSession(game=game, minutes=999, session_date=end),
            GameSession(
                game=unrelated, minutes=999, session_date=last - timedelta(hours=1)
            ),
        ]
    )
    comic_item = Item.objects.create(
        source="manual", media_type="comic", media_id="2", title="Comic"
    )
    comic = Comic.objects.bulk_create([Comic(user=user, item=comic_item)])[0]
    ComicSession.objects.bulk_create(
        [
            ComicSession(
                comic=comic,
                session_date=last - timedelta(seconds=1),
                issues_read=7,
                minutes=25,
            )
        ]
    )
    movie = Item.objects.create(
        source="tmdb", media_type="movie", media_id="3", title="Film"
    )
    Movie.objects.bulk_create(
        [Movie(user=user, item=movie, end_date=end - timedelta(hours=1))]
    )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=end):
        comparison = generate_wrapped(user, 2026, preview=True).data["comparison"]
    assert comparison["previous_days"] == 4
    assert comparison["time"]["before"] == "1 h 25 min"
    assert comparison["time"]["now"] == "1 h 30 min"
    assert comparison["time"]["growth"] == "Games"
    assert comparison["time"]["gain"] == "30 min 00 s"
    assert comparison["through"] == "Jul 09, 15:30"
    game_row, = comparison["evolution"]
    assert game_row["retained"]
    assert game_row["before"]["value"] == "1h 00min"
    assert game_row["now"]["value"] == "1h 30min"
    assert game_row["growth"] == {"title": "Game", "gain": "30min"}
    film, gaming, issues = comparison["rows"]
    assert film["change"] == "New"
    assert (gaming["before"], gaming["now"], gaming["change"]) == (
        "1h 00min",
        "1h 30min",
        "+50%",
    )
    assert (issues["before"], issues["now"], issues["change"]) == ("7", "0", "-100%")
    client.force_login(user)
    response = client.get(reverse("wrapped_year", args=[2026]))
    assert b"Year over year" in response.content
    assert b"Your evolution" in response.content
    assert b"Still #1" in response.content
    assert b"+50%" in response.content


def test_evolution_marks_ties_and_compares_only_returning_picks():
    def describe(key):
        return {"title": key}

    before = {"a": 12, "b": 10, "c": 2}
    now = {"a": 12, "b": 16, "c": 13, "d": 16}
    row = compare_leaders("tv", "TV shows", before, now, describe, str)
    assert row["before"] == {"title": "a", "value": "12", "tied": False}
    assert row["now"] == {"title": "b", "value": "16", "tied": True}
    assert not row["retained"]
    assert row["growth"] == {"title": "c", "gain": "11"}
    assert compare_leaders("tv", "TV shows", {}, now, describe, str) is None
    assert "growth" not in compare_leaders("tv", "TV shows", before, {"d": 9}, describe, str)


def test_comparison_on_leap_day_excludes_march(django_user_model):
    user = django_user_model.objects.create_user(username="leap")
    end = datetime(2024, 2, 29, 12, tzinfo=MADRID)
    item = Item.objects.create(
        source="igdb", media_type="game", media_id="2", title="Game"
    )
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    GameSession.objects.bulk_create(
        [
            GameSession(
                game=game,
                session_date=datetime(2023, 3, 1, tzinfo=MADRID) - timedelta(days=i),
                minutes=10,
            )
            for i in range(4)
        ]
    )
    with timezone.override(MADRID):
        assert annual_comparison(user, end, {}, 2) is None
        comparison = annual_comparison(user, end, {GameSession: 30}, 3)
    assert comparison["rows"][0]["change"] == "0%"


def test_comparison_respects_runtime_overrides_and_partial_music_history(django_user_model):
    from integrations.imports.spotify import import_rows

    user = django_user_model.objects.create_user(username="annual-time")
    item = Item.objects.create(source="tmdb", media_type="movie", media_id="1", title="Film", runtime=100)
    ItemMetadataOverride.objects.create(user=user, item=item, runtime=90)
    Movie.objects.bulk_create([
        Movie(user=user, item=item, end_date=datetime(year, 1, day, 12, tzinfo=MADRID))
        for year in (2025, 2026) for day in (2, 3, 4)
    ])
    import_rows([{"endTime": "2026-01-02 11:00", "trackName": "Song", "artistName": "Band",
                  "msPlayed": 60000}], user.pk)
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    change = data["comparison"]["time"]
    assert change["excluded_music"]
    assert change["before"] == change["now"] == "4 h 30 min"
    assert "growth" not in change
    assert data["time_highlights"]["time"] == "1 h 31 min"


def test_time_highlights_ignore_incomplete_months_and_use_daily_totals():
    daily = {
        datetime(2026, month, day).date(): Counter(tv=tv, music=song)
        for month, tv, song in [(1, 90000, 10000), (2, 60000, 40000), (3, 0, 100000)]
        for day in (1, 2, 3)
    }
    result = time_highlights(daily, datetime(2026, 3, 15, tzinfo=MADRID))
    assert result["day"] == "Jan 01"
    assert result["time"] == "1 min 40 s"
    assert result["shift"] == {
        "before": "January", "after": "February", "format": "Music",
        "from": 10, "to": 40, "points": 30,
    }
    assert time_highlights(daily, CUTOFF)["shift"]["points"] == 60
    assert time_highlights({}, CUTOFF) is None


def test_habits_use_local_time_and_ignore_batches_and_midnight(settings):
    settings.TRACK_TIME = True
    monday = datetime(2026, 6, 1, 21, tzinfo=UTC)
    stamps = Counter(monday + timedelta(days=i % 3, minutes=i) for i in range(10))
    stamps[monday + timedelta(hours=1)] = 1
    stamps[monday + timedelta(hours=8)] = 8
    with timezone.override(MADRID):
        habits = build_habits(stamps, 3, 0)
        assert habits["sample"] == 10
        assert habits["peak_hour"] == "23:00"
        assert habits["name"] == "Night Owl"
        assert [d["count"] for d in habits["weekdays"]] == [4, 3, 3, 0, 0, 0, 0]
        assert build_habits(stamps, 14, 3)["name"] == "Daily Ritual"
        assert build_habits(stamps, 3, 3)["name"] == "Binge Watcher"
        del stamps[monday]
        assert build_habits(stamps, 3, 0) is None
        stamps[monday] = 1
        settings.TRACK_TIME = False
        assert build_habits(stamps, 3, 0) is None


def test_wrapped_habits_and_records_render_from_snapshot(
    client, django_user_model, settings
):
    settings.TRACK_TIME = True
    user = django_user_model.objects.create_user(username="habits")
    item = Item.objects.create(
        source="igdb", media_type="game", media_id="1", title="Game"
    )
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    start = datetime(2026, 6, 6, 10, tzinfo=MADRID)
    GameSession.objects.bulk_create(
        [
            GameSession(
                game=game,
                minutes=5,
                session_date=start + timedelta(days=i % 3, hours=i),
            )
            for i in range(12)
        ]
    )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    assert data["habits"]["name"] == "Weekend Warrior"
    weekday, weekend = data["habits"]["split"]
    assert (weekday["total"], weekend["total"]) == (4, 8)
    assert weekday["average"] == weekend["average"] == 4
    assert sum(part["count"] for part in weekend["parts"]) == 8
    assert data["records"][0]["value"] == "8 activities"
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert b"Weekend Warrior" in page.content
    assert b"Most time logged" in page.content and b"Weekdays" in page.content
    assert page.context["share_card"]["profile"] == "The Loyal Fan"
    assert page.context["opening_title"] == "on repeat"
    assert b"Your media personality" in page.content
    assert b"Busiest week" in page.content
    assert b"12 timed activities" in page.content
    assert page.content.count(b"Your longest streak") == 1
    assert page.content.count(b"Busiest week") == 1
    assert b"perfect-run" not in page.content.split(b"<body")[-1]


def test_streak_calendar_cutoff_and_ties():
    first = CUTOFF.date().replace(year=2026)
    days = {first + timedelta(days=n): 2 for n in range(365)}
    full = streak_calendar(days, CUTOFF)
    assert full["length"] == full["total"] == 365
    assert full["perfect"]
    assert full["months"][-1]["days"] == "s" * 31
    assert full["start"] == "Jan 1" and full["end"] == "Dec 31"
    assert streak_calendar({}, CUTOFF) is None
    del days[first + timedelta(days=182)]
    tied = streak_calendar(days, CUTOFF)
    assert not tied["perfect"]
    assert tied["length"] == 182
    assert "".join(m["days"] for m in tied["months"]) == "s" * 182 + "i" + "a" * 182
    leap = datetime(2024, 2, 29, 9, tzinfo=MADRID)
    partial = streak_calendar({leap.date(): 1}, leap)
    assert partial["total"] == 60
    assert partial["months"][-1]["days"] == "i" * 28 + "s"


def test_variety_counts_formats_not_repeats():
    day = CUTOFF.date()
    assert not activity_records({day: 10}, {day: {"series"}})
    records = activity_records({day: 10}, {day: {"series", "game", "movie"}})
    assert records[0]["value"] == "3 formats"


@pytest.mark.parametrize("missing", ["episode", "season", "repeat"])
def test_unwatched_episodes_do_not_earn_speed_records(django_user_model, missing):
    user = django_user_model.objects.create_user(username="unfinished")
    fields = {"source": "manual", "media_id": "71", "title": "Partly watched"}
    tv = Item.objects.create(media_type="tv", **fields)
    show, = TV.objects.bulk_create([TV(user=user, item=tv)])
    item = Item.objects.create(media_type="season", season_number=1, **fields)
    season, = Season.objects.bulk_create([Season(user=user, item=item, related_tv=show)])
    for model, instance in [(TV, show), (Season, season)]:
        model.history.model.objects.create(
            id=instance.pk, status=Status.COMPLETED, history_date=CUTOFF - timedelta(days=1),
            history_type="~",
        )
    episodes = [
        Item.objects.create(media_type="episode", season_number=1, episode_number=n, **fields)
        for n in (1, 2, 3)
    ]
    if missing == "season":
        Item.objects.create(media_type="season", season_number=2, **fields)
        Item.objects.create(media_type="episode", season_number=2, episode_number=1, **fields)
    watched = {"season": [0, 1, 2], "episode": [0, 2], "repeat": [0, 0, 0]}[missing]
    Episode.objects.bulk_create([
        Episode(related_season=season, item=episodes[n], end_date=CUTOFF - timedelta(days=5 - i))
        for i, n in enumerate(watched)
    ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    records = data["series"]["seasons"]["records"]
    assert [row["label"] for row in records] == (["Fastest season"] if missing == "season" else [])


@pytest.mark.parametrize("calendar", [(), (1, 2), (1, 2, 3)])
def test_tmdb_speed_record_requires_calendar_evidence(django_user_model, calendar):
    user = django_user_model.objects.create_user(username="calendar")
    fields = {"source": "tmdb", "media_id": "72", "title": "Weekly"}
    tv = Item.objects.create(media_type="tv", **fields)
    show, = TV.objects.bulk_create([TV(user=user, item=tv)])
    Item.objects.create(media_type="season", season_number=0, **fields)
    item = Item.objects.create(media_type="season", season_number=1, **fields)
    season, = Season.objects.bulk_create([Season(user=user, item=item, related_tv=show)])
    for model, instance in [(TV, show), (Season, season)]:
        model.history.model.objects.create(
            id=instance.pk, status=Status.COMPLETED, history_date=CUTOFF - timedelta(days=1),
            history_type="~",
        )
    Event.objects.bulk_create([
        Event(item=item, content_number=n, datetime=CUTOFF - timedelta(days=10)) for n in calendar
    ])
    Episode.objects.bulk_create([
        Episode(
            related_season=season, end_date=CUTOFF - timedelta(days=5 - n),
            item=Item.objects.create(media_type="episode", season_number=1, episode_number=n, **fields),
        )
        for n in (1, 2)
    ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    records = data["series"]["seasons"]["records"]
    expected = {"Fastest show", "Fastest season"} if calendar == (1, 2) else set()
    assert {row["label"] for row in records} == expected


def test_eras_compare_time_then_activity_and_skip_empty_quarters():
    months = [{"minutes": {}, "activities": {}} for _ in range(12)]
    months[2] = {"minutes": {"tv": 10}, "activities": {"tv": 3, "music": 1}}
    months[3] = {"minutes": {"tv": 0}, "activities": {"tv": 2, "youtube": 3}}
    months[9] = {"minutes": {"game": 30, "movie": 90}, "activities": {"game": 3, "movie": 1}}
    music = {"monthly_ms": [0, 0, 600001] + [0] * 9}
    eras = QuarterlyActivity().summary(None, months, music)
    assert [(row["quarter"], row["kind"], row["share"]) for row in eras] == [
        (1, "music", 50), (2, "youtube", 60), (4, "movie", 75),
    ]
    assert not eras[1]["timed"]
    assert eras[1]["value"] == "3 activities"


def test_peak_windows_cross_weeks_and_stop_before_day_eight():
    peaks = Peaks()
    start = datetime(2026, 1, 30, tzinfo=MADRID).date()
    for offset in (7, 0, 0, 2, 6):
        peaks.add("channel", start + timedelta(days=offset))
    assert peaks.best("youtube") == (
        "channel", {"kind": "youtube", "value": "4 views", "dates": "Jan 30 – Feb 5"},
    )
    assert peaks.best("tv")[1]["value"] == "2 days in a row"
    single = Peaks()
    single.add("game", start, 30)
    assert single.best("game") is None


def test_series_stories_cross_midnight_and_seasons(client, django_user_model):
    user = django_user_model.objects.create_user(username="shows")
    start = datetime(2026, 1, 31, 23, 30, tzinfo=MADRID)
    for key, minutes, offsets in [
        ("1", 30, [0, 75, 105, 1440, 2880]),
        ("2", 100, [-720, 4320]),
        ("3", None, [5760]),
    ]:
        fields = {"source": "manual", "media_id": key, "title": f"Show {key}"}
        item = Item.objects.create(media_type="tv", **fields)
        show = TV.objects.bulk_create([TV(user=user, item=item)])[0]
        if key == "1":
            TV.history.model.objects.create(
                id=show.pk, status=Status.COMPLETED, history_date=start + timedelta(days=4),
                history_type="~",
            )
            ItemMetadataOverride.objects.create(
                user=user,
                item=item,
                backdrop_url="https://example.com/wide.jpg",
            )
        for season_number in (1, 2):
            fields["season_number"] = season_number
            season_item = Item.objects.create(media_type="season", **fields)
            season = Season.objects.bulk_create(
                [Season(user=user, related_tv=show, item=season_item)]
            )[0]
            for number, offset in enumerate(
                offsets[:2] if season_number == 1 else offsets[2:], 1
            ):
                episode = Item.objects.create(
                    media_type="episode",
                    episode_number=number,
                    runtime=minutes,
                    **fields,
                )
                Episode.objects.bulk_create(
                    [
                        Episode(
                            related_season=season,
                            item=episode,
                            end_date=start + timedelta(minutes=offset),
                        )
                    ]
                )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    story = data["series"]
    assert story["seasons"]["started"] == 3
    assert data["obsessions"][0]["value"] == "3 days in a row"
    assert data["obsessions"][0]["dates"] == "Jan 31 – Feb 2"
    assert data["eras"][0]["kind"] == "tv"
    assert data["eras"][0]["leaders"][0]["title"] == "Show 2"
    assert sum(len(row["starts"]) for row in story["seasons"]["calendar"]) == 3
    assert story["winner"]["title"] == "Show 1"
    assert story["seasons"]["finished"] == 1
    assert story["seasons"]["top"][0]["title"] == "Show 1 S2"
    assert story["seasons"]["records"][0]["title"] == "Show 1"
    assert data["counts"][0]["top"][0]["title"] == "Show 1"
    assert [row["title"] for row in story["by_time"]] == ["Show 2", "Show 1"]
    assert story["share"] == 57
    (marathon,) = story["marathons"]
    assert story["longest"] == marathon
    assert (marathon["first"], marathon["last"], marathon["minutes"]) == (
        "S01E01",
        "S02E01",
        90,
    )
    assert marathon["background"] == "https://example.com/wide.jpg"
    companion = story["companion"]
    assert (companion["days"], companion["streak"], companion["months"]) == (3, 3, 2)
    assert [month["days"] for month in companion["calendar"][:2]] == [1, 2]
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert page.status_code == 200
    for text in (
        b"Your top shows",
        b"Your obsessions",
        b"Your eras",
        b"Show of the year",
        b"Starts &amp; finishes",
        b"Just one more episode",
        b"3 <span>days together",
        b"S02E01",
    ):
        assert text in page.content


@pytest.mark.parametrize(
    "interrupt",
    [
        Screening(CUTOFF),
        Screening(CUTOFF, 2, 30),
        Screening(CUTOFF, 1, None),
        Screening(CUTOFF, 1, 0),
        Screening(CUTOFF + timedelta(minutes=1), 1, 60),
        Screening(CUTOFF - timedelta(minutes=30), 1, 30),
    ],
)
def test_marathon_breaks_on_interruption_batch_or_unreliable_time(interrupt):
    events = [
        Screening(CUTOFF + timedelta(minutes=offset), 1, 30)
        for offset in (-60, -30, 30, 60)
    ]
    assert not list(_runs([interrupt, *events]))


def test_marathon_accepts_45_minute_break_but_not_46():
    events = [
        Screening(CUTOFF + timedelta(minutes=offset), 1, 30)
        for offset in (181, 151, 75, 45, 0)
    ]
    (run,) = _runs(events)
    assert len(run) == 3


def test_marathon_top_five_breaks_ties_by_duration_then_date():
    from types import SimpleNamespace

    show = Item(title="Series", media_id="1")
    screenings = []
    for day, minutes in enumerate([20, 30, 30, 25, 50, 40], start=1):
        start = datetime(2026, 1, day, 9, tzinfo=UTC)
        screenings.extend(
            Screening(start + timedelta(minutes=minutes * n), 1, minutes, 1, n)
            for n in range(1, 4)
        )
    with timezone.override(MADRID):
        rows = _marathons(screenings[::-1], {1: SimpleNamespace(item=show)}, None)
    assert [row["minutes"] for row in rows] == [150, 120, 90, 90, 75]
    assert [row["date"] for row in rows[2:4]] == ["Jan 2", "Jan 3"]

    for day in range(10, 15):
        screenings.extend(Screening(datetime(2026, 1, day, 9, n * 10, tzinfo=UTC), 1, 10, 1, n)
                          for n in range(1, 5))
    ranked, longest = _marathons(screenings, {1: SimpleNamespace(item=show)}, None, include_duration=True)
    assert all(row["count"] == 4 for row in ranked)
    assert longest["minutes"] == 150


def test_revisits_use_consecutive_watches_and_personal_history(
    client, django_user_model
):
    user = django_user_model.objects.create_user(username="repeat")
    other = django_user_model.objects.create_user(username="someone-else")
    film = Item.objects.create(
        media_type="movie", source="tmdb", media_id="1", title="Film"
    )
    ItemMetadataOverride.objects.create(user=user, item=film, title="Personal title")
    start = datetime(2026, 1, 1, tzinfo=MADRID)
    Movie.objects.bulk_create(
        [
            Movie(item=film, user=user, end_date=start + timedelta(days=offset))
            for offset in (99, -500, 60, -10, 0)
        ]
        + [
            Movie(item=film, user=other, end_date=start + timedelta(days=20)),
            Movie(item=film, user=user, end_date=CUTOFF),
        ]
    )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    story = data["revisits"]
    assert story["count"] == 3
    assert story["longest"]["days"] == 60
    assert story["longest"]["title"] == "Personal title"
    (row,) = data["milestones"]
    assert row["first"]["date"] == "Jan 1"
    assert row["last"]["date"] == "Apr 10"
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert b"Worth another watch" in page.content
    assert b"How your year unfolded" in page.content
    assert b"Your year in movies" in page.content
    assert b"Rank movies by" not in page.content
    assert b"Longest movie" not in page.content
    assert b"Most watched" in page.content
    assert data["cinema"]["rated"] == []


def test_movie_chapter_ratings_replays_and_runtime(client, django_user_model):
    user = django_user_model.objects.create_user(username="cinema")
    other = django_user_model.objects.create_user(username="other-cinema")
    films = [
        Item.objects.create(media_type="movie", source="tmdb", media_id=str(n),
                            title=f"Movie {n}", runtime=100)
        for n in range(7)
    ]
    ItemMetadataOverride.objects.create(user=user, item=films[1], title="Director's cut", runtime=150)
    start = datetime(2026, 12, 31, 23, 30, tzinfo=MADRID)
    Movie.objects.bulk_create([
        Movie(item=film, user=user, score=n, end_date=start - timedelta(days=n))
        for n, film in enumerate(films)
    ] + [
        Movie(item=films[0], user=user, score=9.5, end_date=start - timedelta(days=40)),
        Movie(item=films[0], user=user, score=10, end_date=CUTOFF),
        Movie(item=films[1], user=other, score=10, end_date=start),
    ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    cinema = data["cinema"]
    assert [row["title"] for row in cinema["rated"]] == [f"Movie {n}" for n in (0, 6, 5, 4, 3)]
    assert cinema["rated"][0]["score"] == "9.5"
    assert cinema["records"][0] == {"label": "Busiest month", "title": "December", "value": "7 viewings"}
    assert cinema["records"][1] == {"label": "Longest movie", "title": "Director's cut", "value": "2h 30min"}
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert page.context["movies"]["distinct"] == 7
    assert page.context["movies"]["count"] == 8
    assert page.context["movies"]["minutes"] == 850
    assert b"Rank movies by" in page.content
    assert b"What you enjoyed" not in page.content
    assert page.content.count(b"Your year in movies") == 1


def test_snapshot_counts_dated_activity_and_freezes_at_publication(django_user_model):
    user = django_user_model.objects.create_user(username="wrapped")
    show_item = Item.objects.create(
        source="tmdb", media_type="tv", media_id="1", title="Series"
    )
    season_item = Item.objects.create(
        source="tmdb",
        media_type="season",
        media_id="1",
        season_number=1,
        title="Season",
    )
    episode_item = Item.objects.create(
        source="tmdb",
        media_type="episode",
        media_id="1",
        season_number=1,
        episode_number=1,
        title="Episode",
        runtime=40,
    )
    film_item = Item.objects.create(
        source="tmdb", media_id="2", title="Movie", runtime=100
    )
    game_item = Item.objects.create(
        source="igdb", media_type="game", media_id="3", title="Game"
    )
    show = TV.objects.bulk_create([TV(user=user, item=show_item)])[0]
    season = Season.objects.bulk_create(
        [Season(user=user, item=season_item, related_tv=show)]
    )[0]
    game = Game.objects.bulk_create([Game(user=user, item=game_item, score=9)])[0]
    ItemMetadataOverride.objects.create(user=user, item=episode_item, runtime=35)
    start = datetime(2026, 1, 1, tzinfo=MADRID)
    Episode.objects.bulk_create(
        [
            Episode(
                related_season=season,
                item=episode_item,
                end_date=start - timedelta(seconds=1),
            ),
            Episode(related_season=season, item=episode_item, end_date=start),
            Episode(
                related_season=season,
                item=episode_item,
                end_date=start + timedelta(days=1),
            ),
            Episode(related_season=season, item=episode_item, end_date=CUTOFF),
            Episode(related_season=season, end_date=start),
        ]
    )
    Movie.objects.bulk_create(
        [Movie(user=user, item=film_item, end_date=CUTOFF - timedelta(seconds=1))]
    )
    GameSession.objects.bulk_create(
        [
            GameSession(game=game, minutes=30, session_date=start + timedelta(hours=5)),
            GameSession(game=game, minutes=20, session_date=CUTOFF),
        ]
    )

    with (
        timezone.override(MADRID),
        patch.object(
            timezone, "now", return_value=(CUTOFF - timedelta(days=5)).astimezone(UTC)
        ),
    ):
        with pytest.raises(ValueError, match="before its cutoff"):
            generate_wrapped(user, 2026)
        preview = generate_wrapped(user, 2026, preview=True)
    assert preview.is_preview
    assert preview.data["activity_count"] == 3

    with (
        timezone.override(MADRID),
        patch.object(timezone, "now", return_value=CUTOFF.astimezone(UTC)),
    ):
        official = generate_wrapped(user, 2026)
        assert official.pk == preview.pk
        assert not official.is_preview
        assert official.period_end.isoformat() == "2026-12-31"
        assert official.data["activity_count"] == 4
        assert official.data["revisits"]["count"] == 2
        assert official.data["revisits"]["longest"]["detail"] == "S01E01"
        assert official.data["milestones"][0]["last"] is None
        assert official.data["active_days"] == 3
        assert official.data["longest_streak"] == 2
        assert official.data["spotlight"]["formats"] == {"TV": 1, "Games": 1}
        assert official.data["spotlight"]["time"] == "1 h 05 min"
        assert official.data["personal_bests"]["partial"] == [2025]
        assert official.data["estimated_minutes"] == 170
        assert official.data["recorded_minutes"] == 30
        months = official.data["months"]
        assert months[0]["activities"] == {"tv": 2, "game": 1}
        assert months[0]["minutes"] == {"tv": 70, "game": 30}
        assert months[-1]["minutes"] == {"movie": 100}
        assert sum(sum(m["activities"].values()) for m in months) == official.data["activity_count"]
        assert sum(sum(m["minutes"].values()) for m in months) == 200
        assert [month["count"] for month in official.data["months"]] == [3] + [
            0
        ] * 10 + [1]
        assert [favorite["title"] for favorite in official.data["favorites"]] == [
            "Series",
            "Game",
            "Game",
        ]
        GameSession.objects.filter(game=game).delete()
        assert generate_wrapped(user, 2026, preview=True).data == official.data


def test_reading_counts_distinct_days_and_format_units(client, django_user_model):
    user = django_user_model.objects.create_user(username="reader")
    start = datetime(2026, 3, 5, 14, tzinfo=MADRID)
    for model in (Book, Comic, Manga):
        title = model.__name__
        item = Item.objects.create(
            source="manual", media_id="1", media_type=title.lower(), title=title
        )
        media = model.objects.bulk_create([model(user=user, item=item)])[0]
        if model is Book:
            BookSession.objects.create(book=media, session_date=start, minutes=20)
        elif model is Comic:
            ComicSession.objects.create(
                comic=media, session_date=start, minutes=30, issues_read=5
            )
        else:
            for number in (1, 2):
                MangaSession.objects.create(
                    manga=media,
                    chapter_number=number,
                    session_date=start + timedelta(days=number - 1),
                )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    assert data["reading_days"] == 2
    assert [row["value"] for row in data["reading_records"]] == [
        "30min", "50min", "Mar 5 – Mar 6", "5 issues", "2 chapters",
    ]
    assert data["revisits"] is None
    assert data["milestones"][-1]["last"]["detail"] == "Chapter 2"
    assert [(row["count"], row["reading_days"]) for row in data["counts"]] == [
        (1, 1),
        (5, 1),
        (2, 2),
    ]
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert b"Between the pages" in page.content
    assert b"5 issues" in page.content
    assert b"2 chapters" in page.content
    assert b"1 session" in page.content
    assert b"What you enjoyed" not in page.content


@pytest.mark.parametrize(("formats", "favorite", "expected"), [
    ({"music": 6, "tv": 4}, 4, "The Soundtrack"),
    ({"youtube": 7, "tv": 3}, 6, "The Loyal Fan"),
    ({"youtube": 7, "tv": 3}, 4, "The Channel Surfer"),
    ({"youtube": 4, "game": 3, "tv": 3}, 1, "The All-Rounder"),
    ({"movie": 5, "tv": 3, "book": 1, "game": 1}, 1, "The Explorer"),
])
def test_personality_requires_enough_activity_and_breaks_ties(formats, favorite, expected):
    summary = {"activity_count": 10, "active_days": 3, "series": {}, "months": [{"activities": formats}]}
    titles = Counter(range(10 - formats.get("music", 0) - favorite + 1))
    titles[0] = favorite
    result = personality(summary, titles, {}, None, None)
    assert result["name"] == expected
    assert len(result["facts"]) == 3
    summary["active_days"] = 2
    assert personality(summary, titles, {}, None, None) is None


def test_game_platform_totals_and_monthly_progress(django_user_model):
    user = django_user_model.objects.create_user(username="platforms")
    item = Item.objects.create(source="igdb", media_type="game", media_id="78", title="Game")
    start = datetime(2026, 1, 5, 14, tzinfo=MADRID)
    game = Game.objects.bulk_create([Game(
        user=user, item=item, status=Status.COMPLETED, start_date=start,
        end_date=start + timedelta(days=40),
    )])[0]
    for offset, percent, platform in [(0, 0, "PS5"), (1, 20, "ps5"), (40, 100, "")]:
        GameSession.objects.create(game=game, session_date=start + timedelta(days=offset),
                                   minutes=20, percentage_progress=percent, platform=platform)
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data["gaming"]
    assert data["trend"]["platforms"] == [
        {"name": "PS5", "time": "40min"}, {"name": "Unspecified", "time": "20min"},
    ]
    assert [point["value"] for point in data["trend"]["points"]] == [20, 100]
    assert data["records"][-1]["label"] == "Fastest finish"


def test_game_comeback_and_session_records(client, django_user_model):
    user = django_user_model.objects.create_user(username="gamer")
    item = Item.objects.create(
        source="igdb", media_type="game", media_id="1", title="Game"
    )
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    start = datetime(2026, 1, 5, 14, tzinfo=MADRID)
    GameSession.objects.bulk_create(
        [
            GameSession(
                game=game, session_date=start + timedelta(hours=offset), minutes=minutes
            )
            for offset, minutes in [(-960, 200), (0, 60), (3, 10), (24, 20)]
        ]
    )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
    assert data["gaming"]["average"] == "30min"
    assert data["obsessions"][0]["value"] == "1h 30min"
    assert data["eras"][0]["value"] == "1 h 30 min"
    assert data["gaming"]["trend"]["platforms"] == []
    assert data["gaming"]["days"] == 2
    assert [row["value"] for row in data["gaming"]["records"]] == [
        "1h 00min · Jan 5",
        "3 sessions",
        "2 days",
        "After 40 days",
    ]
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert b"Your most played" in page.content
    assert b"After 40 days" in page.content


def test_youtube_categories_count_replays_and_rank_channels(
    django_user_model, client
):
    user = django_user_model.objects.create_user(username="videos")
    channel_item = Item.objects.create(
        source="youtube",
        media_type="youtube",
        media_id="1",
        title="Channel",
    )
    season_item = Item.objects.create(
        source="youtube",
        media_type="season",
        media_id="1",
        season_number=2026,
        title="2026",
    )
    channel = TV.objects.bulk_create([TV(user=user, item=channel_item)])[0]
    season = Season.objects.bulk_create(
        [
            Season(user=user, item=season_item, related_tv=channel),
        ]
    )[0]
    videos = Item.objects.bulk_create(
        [
            Item(
                source="youtube",
                media_type="episode",
                media_id="1",
                season_number=2026,
                episode_number=number,
                runtime=number,
                title=f"Video {number}",
                youtube_video_id=f"video00000{number}" if number < 6 else None,
                image="https://i.ytimg.com/vi/video000006/hqdefault.jpg"
                if number == 6
                else "",
            )
            for number in range(1, 8)
        ]
    )
    viewed = datetime(2026, 12, 1, tzinfo=MADRID)
    Episode.objects.bulk_create(
        [
            Episode(related_season=season, item=item, end_date=viewed)
            for item in [*videos, videos[0]]
        ]
    )
    ItemMetadataOverride.objects.create(user=user, item=videos[0], runtime=10)
    with (
        timezone.override(MADRID),
        patch.object(timezone, "now", return_value=CUTOFF.astimezone(UTC)),
        patch(
            "app.wrapped.video_categories",
            return_value={f"video00000{number}": "Gaming" for number in range(1, 7)},
        ) as categories,
    ):
        recap = generate_wrapped(user, 2026)
    categories.assert_called_once_with(
        {f"video00000{number}" for number in range(1, 7)}
    )
    gaming, other = recap.data["youtube_categories"]
    assert recap.data["obsessions"][0]["value"] == "8 views"
    assert recap.data["eras"][0]["quarter"] == 4
    assert recap.data["eras"][0]["leaders"][0]["title"] == "Channel"
    assert (
        gaming["label"],
        gaming["distinct"],
        gaming["count"],
        gaming["minutes"],
    ) == (
        "Gaming",
        6,
        7,
        40,
    )
    assert [row["title"] for row in gaming["top"]] == ["Channel"]
    assert gaming["top"][0]["time"] == "40min"
    assert gaming["top"][0]["count"] == 7
    assert other["top"][0]["time"] == "7min"
    assert (other["label"], other["count"], other["minutes"]) == ("Uncategorized", 1, 7)
    assert recap.data["youtube_distinct"] == 7
    assert recap.data["revisits"]["count"] == 1
    assert recap.data["revisits"]["longest"] is None
    assert recap.data["revisits"]["winners"][0]["title"] == "Video 1"
    assert recap.data["counts"][0]["minutes"] == 47
    channels = recap.data["channels"]
    assert channels["by_views"][0]["count"] == 8
    assert channels["by_time"][0]["time"] == "47min"
    assert [record["value"] for record in channels["records"]] == [
        "10min",
        "2 views",
        "47min",
        "8 views",
    ]
    client.force_login(user)
    url = reverse("wrapped_year", args=[2026])
    html = client.get(url).content
    assert b"Your top channels" in html
    assert b'Duration known for 8 of 8 views' in html
    assert b'aria-label="Share Gaming channels"' in html
    assert b'x-data="{ timed: true }"' in html
    assert b"Top channels by watch time" in html
    assert b"Top videos by views" not in html
    # Older snapshots contain individual videos, without their channel IDs.
    gaming.pop("ranking")
    gaming["top"] = [{"title": "Original video", "count": 2, "time": "20min"}]
    recap.save(update_fields=["data"])
    html = client.get(url).content
    assert b"Top videos by views" in html
    assert b"Original video" in html
    assert b'aria-label="Share Gaming channels"' not in html


def test_youtube_channel_minutes_are_scoped_to_category(django_user_model):
    from app.wrapped import _TitleActivity, _youtube_breakdown

    user = django_user_model.objects.create_user(username="channel-ranking")
    channels = Item.objects.bulk_create([
        Item(source="youtube", media_type="youtube", media_id=str(i), title=f"Channel {i}")
        for i in range(6)
    ])
    videos = {
        (f"game{i}", item.pk): _TitleActivity(item, 1, i + 1)
        for i, item in enumerate(channels)
    }
    videos["short", channels[0].pk] = _TitleActivity(channels[0], 3, 3)
    videos["sports", channels[0].pk] = _TitleActivity(channels[0], 1, 90)
    categories = {key: "Sports" if key == "sports" else "Gaming" for key, _ in videos}
    with patch("app.wrapped.video_categories", return_value=categories):
        sports, gaming = _youtube_breakdown(user, videos)
    assert sports["share"] == 78.9
    assert gaming["share"] == 21.1
    assert (gaming["distinct"], gaming["count"], gaming["minutes"]) == (7, 9, 24)
    assert [row["title"] for row in gaming["top"]] == [
        "Channel 5", "Channel 4", "Channel 0", "Channel 3", "Channel 2",
    ]
    assert gaming["top"][2]["time"] == "4min"
    assert sports["top"][0]["time"] == "1h 30min"


def test_legacy_categories_fall_back_to_views_without_mutating_the_snapshot():
    from app.wrapped import youtube_categories_by_time

    groups = [{"label": "News", "count": 1}, {"label": "Sports", "count": 3}]
    ranked = youtube_categories_by_time(groups)
    assert [(row["label"], row["share"]) for row in ranked] == [("Sports", 75), ("News", 25)]
    assert not ranked[0]["by_time"]
    assert "share" not in groups[0]
    groups[0]["minutes"] = 30
    assert youtube_categories_by_time(groups)[0]["share"] == 100


def test_channel_growth_uses_returning_channels_and_three_month_regulars(django_user_model):
    user = django_user_model.objects.create_user(username="channel-trends")
    for key, title, months in [
        ("11", "Returning", [(2025, 1), (2026, 1), (2026, 12)]),
        ("12", "Regular", [(2025, 2), (2025, 4), (2025, 12)]),
        ("13", "One-off", [(2025, 5)]),
        ("14", "Consistent", [(2026, 2), (2026, 4), (2026, 8)]),
        ("15", "Another regular", [(2025, 3), (2025, 6), (2025, 9)]),
    ]:
        fields = {"source": "youtube", "media_id": key, "title": title}
        item = Item.objects.create(media_type="youtube", **fields)
        channel = TV.objects.bulk_create([TV(user=user, item=item)])[0]
        season_item = Item.objects.create(media_type="season", season_number=1, **fields)
        season = Season.objects.bulk_create([Season(user=user, item=season_item, related_tv=channel)])[0]
        video = Item.objects.create(media_type="episode", season_number=1, episode_number=1, **fields)
        Episode.objects.bulk_create([
            Episode(related_season=season, item=video, end_date=datetime(y, m, 2, tzinfo=MADRID))
            for y, m in months
        ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        trend = generate_wrapped(user, 2026).data["channels"]["trend"]
    assert [row["title"] for row in trend["records"]] == [
        "Returning", "Regular", "Another regular", "Consistent",
    ]
    assert trend["records"][-1]["value"] == "3 active months"
    assert trend["records"][0]["value"] == "+1 view vs 2025"


def test_discovery_chapter_handles_archives_and_music_refresh():
    assert _discovery_chapter({}) is None
    data = {"discoveries": [{"new": 0, "total": 3}]}
    assert _discovery_chapter(data) is None
    artist = {"kind": "music", "new": 2, "total": 5, "title": "Singer"}
    data["music"] = {"artist_discovery": artist}
    chapter = _discovery_chapter(data)
    assert chapter["picks"] == [artist]
    assert chapter["share"] == 25
    assert chapter["returning"] == 6
    data["spotify_incomplete"] = True
    assert _discovery_chapter(data) is None


def test_discoveries_use_local_history_and_linked_shows(client, django_user_model):
    user = django_user_model.objects.create_user(username="discover")
    other = django_user_model.objects.create_user(username="other")
    start = datetime(2026, 1, 1, tzinfo=MADRID)
    for source, key, day in [("tmdb", "42", -1), ("manual", "88", 1), ("tmdb", "99", 2)]:
        fields = {"source": source, "media_id": key, "title": f"Show {key}"}
        item = Item.objects.create(media_type="tv", tmdb_id="42" if source == "manual" else None, **fields)
        show = TV.objects.bulk_create([TV(user=user, item=item)])[0]
        season_item = Item.objects.create(media_type="season", season_number=1, **fields)
        season = Season.objects.bulk_create([Season(user=user, related_tv=show, item=season_item)])[0]
        episode = Item.objects.create(media_type="episode", season_number=1, episode_number=1, **fields)
        offsets = {"42": [-3, -2, -1], "88": [1, 3, 4, 5]}.get(key, [day])
        Episode.objects.bulk_create([
            Episode(related_season=season, item=episode, end_date=start + timedelta(days=offset))
            for offset in offsets
        ])
    game_item = Item.objects.create(media_type="game", source="igdb", media_id="1", title="Game")
    mine, theirs = Game.objects.bulk_create([Game(user=u, item=game_item) for u in (user, other)])
    GameSession.objects.bulk_create([
        GameSession(game=game, minutes=10, session_date=start + timedelta(minutes=offset))
        for game, offset in [(theirs, -1), (mine, 0), (mine, 70)]
    ])
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        generate_wrapped(user, 2026)
        client.force_login(user)
        page = client.get(reverse("wrapped_year", args=[2026]))
    story = page.context["discoveries"]
    assert (story["new"], story["returning"], story["share"]) == (2, 1, 66.7)
    assert [row["title"] for row in story["picks"]] == ["Show 99", "Game"]
    assert b"Your discoveries" in page.content
    show_row, = page.context["evolution"]
    assert show_row["retained"]
    assert show_row["growth"]["gain"] == "1 episode"


def test_channel_discoveries_and_rankings_use_different_metrics(django_user_model):
    user = django_user_model.objects.create_user(username="channels")
    for key, title, minutes, offsets in [
        ("1", "Returning", 20, [-1, 1, 2]),
        ("2", "New channel", 30, [3]),
        ("3", "Short clips", 1, [1, 2, 3]),
    ]:
        fields = {"source": "youtube", "media_id": key, "title": title}
        item = Item.objects.create(media_type="youtube", **fields)
        channel = TV.objects.bulk_create([TV(user=user, item=item)])[0]
        season_item = Item.objects.create(
            media_type="season", season_number=2026, **fields
        )
        season = Season.objects.bulk_create(
            [Season(user=user, item=season_item, related_tv=channel)]
        )[0]
        video = Item.objects.create(
            media_type="episode",
            season_number=2026,
            episode_number=1,
            runtime=minutes,
            **fields,
        )
        Episode.objects.bulk_create(
            [
                Episode(
                    related_season=season,
                    item=video,
                    end_date=datetime(2026, 1, 1, tzinfo=MADRID)
                    + timedelta(days=offset),
                )
                for offset in offsets
            ]
        )
    with timezone.override(MADRID), patch.object(timezone, "now", return_value=CUTOFF):
        data = generate_wrapped(user, 2026).data
        story = data["channels"]
    group, = data["discoveries"]
    assert (group["new"], group["total"], group["title"]) == (2, 3, "New channel")
    assert story["by_views"][0]["title"] == "Short clips"
    assert story["trend"]["share"] == 100
    assert story["trend"]["leaders"][0]["months"][0]["count"] == 3
    assert story["trend"]["records"][0]["value"] == "3 days in a row"
    assert story["by_time"][0]["title"] == "Returning"
    assert story["records"][0]["title"] == "New channel"
    assert story["records"][2]["title"] == "New channel"


def test_youtube_category_lookup_batches_and_reuses_resolved_videos(settings):
    settings.YOUTUBE_API_KEY = "test-key"
    ids = {f"wrapped_test_{number}" for number in range(51)}

    def items(resource, batch, fields, **parameters):
        if resource == "videos":
            return [
                {"id": video_id, "snippet": {"categoryId": "20"}} for video_id in batch
            ]
        assert resource == "videoCategories"
        return [{"id": "20", "snippet": {"title": "Gaming"}}]

    with patch("app.providers.youtube._category_items", side_effect=items) as lookup:
        expected = dict.fromkeys(ids, "Gaming")
        assert video_categories(ids) == expected
        assert [
            (call.args[0], len(call.args[1])) for call in lookup.call_args_list
        ] == [
            ("videos", 50),
            ("videos", 1),
            ("videoCategories", 1),
        ]
        lookup.reset_mock()
        assert video_categories(ids) == expected
        lookup.assert_not_called()


def test_monthly_chart_independent_peaks_and_missing_times():
    assert not _monthly_chart({"months": [{"label": "Jan", "count": 1}]})
    months = [
        {"label": "Jan", "activities": {"book": 2, "music": 1}, "minutes": {"book": 0}},
        {"label": "Feb", "activities": {"youtube": 1}, "minutes": {"youtube": 90}},
        {"label": "Mar", "activities": {}, "minutes": {}},
    ]
    chart = _monthly_chart({"months": months, "music": {"monthly_ms": [30000, 0, 0]}})
    assert chart["activities"]["peak"] == 0
    assert chart["time"]["peak"] == 1
    assert [row["total"] for row in chart["time"]["bars"]] == ["30 s", "1 h 30 min", "0 s"]
    assert [row["total"] for row in chart["activities"]["bars"]] == ["3", "1", "0"]
    assert {s["label"] for s in chart["activities"]["bars"][0]["slices"]} == {"Reading", "YouTube", "Music"}
    assert set(_monthly_chart({"months": months[:1]})) == {"activities"}


def test_personal_bests_exclude_partial_years_and_keep_first_tie():
    first = CUTOFF.date().replace(year=2026)
    last = CUTOFF.date() - timedelta(days=1)
    counts = {first: 4, first + timedelta(days=1): 1, last: 2}
    current = measures(counts, 2, 4, 90)
    previous = measures(counts, 2, 3, 110)
    partial = measures({first: 100}, 1, 50, 900)
    result = personal_bests(2026, current, [(2024, partial), (2025, previous)])
    assert result["partial"] == [2024]
    assert result["new"] == 1
    assert [row["year"] for row in result["rows"]] == [2025, 2025, 2025, 2026, 2025]
    assert result["rows"][-1]["value"] == "1 h 50 min"
    assert personal_bests(2026, current, []) is None


def test_perfect_day_prefers_variety_and_avoids_repeating_spotlight(settings):
    settings.TRACK_TIME = True
    stamp = datetime(2026, 8, 8, 12, tzinfo=MADRID)
    day = stamp.date()
    later = stamp + timedelta(days=1)
    games = [(stamp, "Games", "Game", "", 60000)] * 10
    assert perfect_day(None, {day: games}, day, []) is None
    assert perfect_day(None, {}, None, []) is None
    mixed = [(later, kind, kind, "", 60000) for kind in ("TV", "Games", "Movies")]
    moments = {day: games + [(stamp, "TV", "A", "", 0), (stamp, "Movies", "B", "", 0)],
               later.date(): mixed}
    result = perfect_day(None, moments, day, [])
    assert result["date"] == "Sunday, August 9"
    assert result["count"] == 3
    assert all(not row["clock"] for row in result["timeline"])
    moments[day].append((stamp, "YouTube", "Channel", "", 0))
    assert perfect_day(None, moments, day, [])["count"] == 13


def test_perfect_day_saved_with_local_session_and_full_totals(client, django_user_model, settings):
    settings.TRACK_TIME = True
    user = django_user_model.objects.create_user(username="variety")
    start = datetime(2025, 6, 3, 1, tzinfo=MADRID)
    film = Item.objects.create(media_id="1", source="tmdb", title="Film", runtime=90)
    Movie.objects.bulk_create([Movie(user=user, item=film, end_date=start + timedelta(hours=20))])
    item = Item.objects.create(media_id="1", source="igdb", media_type="game", title="Game")
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    GameSession.objects.bulk_create([
        GameSession(game=game, session_date=start + timedelta(hours=h), minutes=m)
        for h, m in [(8, 10), (12, 45)]
    ])
    for i in range(2):
        SpotifyListen.objects.create(
            user=user, ended_at=start + timedelta(minutes=3 * i), title=f"Track {i}",
            artist="Singer", fingerprint=str(i), ms_played=180000,
        )
    with timezone.override(MADRID):
        recap = generate_wrapped(user, 2025)
    story = recap.data["perfect_day"]
    assert story["date"] == "Tuesday, June 3"
    assert story["count"] == 4
    assert story["time"] == "2 h 31 min"
    assert [row["clock"] for row in story["timeline"]] == ["00:57", "13:00", "21:00"]
    assert story["timeline"][0]["plays"] == "2 plays"
    assert "Track 1" in story["timeline"][0]["title"]
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2025]))
    assert b"Your perfect day" in page.content
    assert b"Your busiest day" in page.content
    assert b"Your media twins" not in page.content


def test_media_twins_intersect_plays_without_counting_gaps_or_duplicates(client, django_user_model, settings):
    settings.TRACK_TIME = True
    user = django_user_model.objects.create_user(username="twins")
    other = django_user_model.objects.create_user(username="elsewhere")
    start = datetime(2025, 6, 3, 12, tzinfo=MADRID)

    def at(minutes):
        return start + timedelta(minutes=minutes)

    item = Item.objects.create(media_id="1", source="igdb", media_type="game", title="Game")
    game = Game.objects.bulk_create([Game(user=user, item=item)])[0]
    GameSession.objects.bulk_create([
        GameSession(game=game, session_date=at(10), minutes=10),
        GameSession(game=game, session_date=at(9), minutes=4),
        GameSession(game=game, session_date=at(50), minutes=20, source="history"),
    ])
    book = Item.objects.create(media_id="2", source="manual", media_type="book", title="Book")
    reading = Book.objects.bulk_create([Book(user=user, item=book)])[0]
    BookSession.objects.create(book=reading, session_date=at(15), minutes=10)
    for i, (owner, minute, played, length, api, artist) in enumerate([
        (user, 0, 60, 60, False, "Before"),
        (user, 3, 0, 240, True, "API"),
        (user, 8, 120, 300, False, "Actual"),
        (user, 8, 0, 120, True, "Duplicate"),
        (user, 16, 180, 180, False, "Reader"),
        (other, 6, 180, 180, False, "Unrelated"),
        (user, 12, 0, 120, False, "Skipped"),
    ]):
        SpotifyListen.objects.create(
            user=owner, ended_at=at(minute), title=f"Track {i}", artist=artist, fingerprint=str(i),
            ms_played=played * 1000, duration_ms=length * 1000, from_api=api,
        )
    with timezone.override(MADRID):
        recap = generate_wrapped(user, 2025)
    listening = recap.data["music"]
    assert listening["ms"] == 1020000  # Full lengths are unchanged, including simultaneous plays.
    twins = listening["twins"]
    assert (twins["time"], twins["eligible"], twins["share"]) == ("7 min 00 s", "15 min 00 s", 46.7)
    assert (twins["gaming"], twins["reading"]) == ("5 min 00 s", "4 min 00 s")
    assert [row["title"] for row in twins["picks"]] == ["Game", "API", "Track 2", "Track 4"]
    assert [row["time"] for row in twins["picks"]] == ["5 min 00 s", "3 min 00 s", "2 min 00 s", "2 min 00 s"]
    client.force_login(user)
    assert b"Your media twins" in client.get(reverse("wrapped_year", args=[2025])).content


@pytest.mark.parametrize("model", [Manga, Comic])
def test_media_twins_clip_reading_at_year_boundary(model, django_user_model, settings):
    from app.wrapped_twins import media_twins

    settings.TRACK_TIME = True
    user = django_user_model.objects.create_user(username="newyear")
    item = Item.objects.create(media_id="1", source="manual", media_type=model.__name__.lower(), title="Reading")
    media = model.objects.bulk_create([model(user=user, item=item)])[0]
    stamp = CUTOFF + timedelta(minutes=2)
    if model is Manga:
        MangaSession.objects.create(manga=media, session_date=stamp, minutes=10, chapter_number=1)
    else:
        ComicSession.objects.create(comic=media, session_date=stamp, minutes=10)
    SpotifyListen.objects.create(user=user, ended_at=stamp, title="Song", artist="Singer",
                                 ms_played=240000, fingerprint="play")
    rows = SpotifyListen.objects.filter(user=user)
    with timezone.override(MADRID):
        twins = media_twins(user, rows, CUTOFF, stamp + timedelta(seconds=1))
        assert twins["share"] == 100
        assert twins["reading"] == twins["eligible"] == "2 min 00 s"
        assert not twins["gaming"]
        rows.update(ms_played=59000)
        assert media_twins(user, rows, CUTOFF, stamp + timedelta(seconds=1)) is None
        rows.update(ms_played=240000)
        settings.TRACK_TIME = False
        assert media_twins(user, rows, CUTOFF, stamp + timedelta(seconds=1)) is None


def test_spotlight_sampling_keeps_totals_and_hides_batch_times(settings):
    settings.TRACK_TIME = True
    stamp = CUTOFF + timedelta(hours=12)
    entries = [(stamp, "Games", "Game", "", 60000)] * 10
    entries.append((stamp + timedelta(minutes=5), "Music", "5 plays", "", 300000))
    result = busiest_day(stamp.date(), entries)
    assert result["count"] == 11
    assert result["time"] == "15 min 00 s"
    assert len(result["timeline"]) == 8
    assert not result["timeline"][0]["clock"]
    assert result["timeline"][-1]["title"] == "5 plays"
    assert result["timeline"][-1]["clock"]
    settings.TRACK_TIME = False
    assert not any(e["clock"] for e in busiest_day(stamp.date(), entries)["timeline"])


def test_time_breakdown_from_snapshot(client, django_user_model):
    user = django_user_model.objects.create_user(username="time-chart")
    groups = {
        "Movies watched": 60, "Episodes watched": 120, "YouTube videos watched": 180,
        "Play sessions": 60, "Book reading sessions": 15, "Manga chapters read": 15,
        "Comic issues read": 30,
    }
    AnnualWrapped.objects.create(
        user=user, year=2025, period_end=datetime(2025, 1, 3).date(),
        data={
            "activity_count": 8, "active_days": 1, "estimated_minutes": 360,
            "recorded_minutes": 120, "music": {"ms": 60 * 60000, "time": "1 h"},
            "counts": [{"label": name, "minutes": value, "top": []} for name, value in groups.items()],
        },
    )
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2025]))
    breakdown = page.context["breakdown"]
    assert breakdown["average"] == "3 h 00 min"
    assert breakdown["total"] == page.context["share_card"]["total"] == "9h 00min"
    assert breakdown["days"] == 0.375
    assert breakdown["rows"][0]["days"] == 0.125
    assert breakdown["films"] == 4.5
    assert breakdown["workdays"] == 1.125
    rows = breakdown["rows"]
    assert [r["label"] for r in rows] == ["YouTube", "TV Shows", "Movies", "Games", "Reading", "Music"]
    assert len({r["color"] for r in rows}) == 6
    assert sum(r["percent"] for r in rows) == pytest.approx(100)
    assert rows[-2]["time"] == "1h 00min"
    assert page.content.count(b'pathLength="100"') == 6


def test_time_breakdown_handles_short_listens_and_missing_category_totals():
    assert not _time_breakdown({}, 365)
    data = {"estimated_minutes": 60, "recorded_minutes": 120, "music": {"ms": 30000}}
    rows = _time_breakdown(data, 365)["rows"]
    assert [r["label"] for r in rows] == ["Games & reading", "Watch time", "Music"]
    assert rows[-1]["time"] == "30 s"
    assert _time_breakdown({"music": {"ms": 30000}}, 365)["total"] == "30 s"


def test_opening_mosaic_includes_music_without_repeating_covers():
    data = {
        "favorites": [{"image": "poster"}],
        "music": {"rankings": {"ms": {
            "Artists": [{"cover": "poster"}],
            "Albums": [{"cover": "album"}],
        }}},
        "counts": [{"label": "Movies watched", "top": [{"image": str(i)} for i in range(7)]}],
    }
    assert _chapters(data)["covers"] == ["poster", "album", "0", "1", "2", "3"]
    assert _chapters({"music": None})["covers"] == []


def test_card_combines_five_favorites_and_handles_sparse_years():
    artist = {"name": "Artist", "cover": "https://example.com/portrait", "time": "8 h", "uri": "private"}
    music = {"rankings": {"ms": {"Artists": [artist]}}}
    favorites = [
        {"label": label, "title": label, "value": "10", "notes": "private"}
        for label in ("Most-watched show", "Most-watched channel", "Most-played game", "Highest-rated title")
    ]
    rows = _card_favorites({"music": music, "favorites": favorites})
    assert [row["kind"] for row in rows] == ["tv", "youtube", "game", "music", "rating"]
    assert len({row["color"] for row in rows}) == 5
    assert rows[3]["image"] == artist["cover"]
    assert "private" not in str(rows)
    assert _card_favorites({"music": music}) == [rows[3]]
    film = {"title": "Film", "score": "9"}
    full = _card_favorites({"music": music, "favorites": favorites, "cinema": {"rated": [film]}})
    assert [row["kind"] for row in full] == ["tv", "youtube", "game", "music", "movie"]
    assert len(_card_favorites({"favorites": [favorites[0]] * 2})) == 1
    assert _card_favorites({}) == []
    assert _card_favorites({"cinema": {"rated": [{"title": "Film", "score": "9"}]}})[0]["value"] == "9 / 10"


def test_favorites_fill_short_year_with_channels_instead_of_individual_videos():
    channels = [{"title": f"Channel {n}", "count": 10 - n} for n in range(6)]
    data = {
        "favorites": [{"label": "Most-watched channel", "title": "Channel 0"}],
        "channels": {"by_views": channels},
        "counts": [{"label": "YouTube videos watched", "top": [{"title": "Video"}]}],
    }
    assert [row["title"] for row in _card_favorites(data)] == [f"Channel {n}" for n in range(5)]
    data["channels"] = None
    assert [row["title"] for row in _card_favorites(data)] == ["Channel 0"]


def test_closing_uses_edition_profile_and_falls_back_to_available_facts():
    assert "23:00" in _closing_line({"habits": {"name": "Night Owl", "peak_hour": "23:00"}})
    assert "Show" in _closing_line({
        "personality": {"name": "The Binge Master"},
        "series": {"marathons": [{"count": 7, "title": "Show"}]},
    })
    assert "Singer" in _closing_line({
        "personality": {"name": "The Soundtrack"},
        "music": {"rankings": {"ms": {"Artists": [{"name": "Singer"}]}}},
    })
    assert "12 days" in _closing_line({"longest_streak": 12, "personality": None})
    assert _closing_line({})


def test_closing_links_only_to_users_earlier_edition(client, django_user_model):
    user = django_user_model.objects.create_user(username="endcredits")
    other = django_user_model.objects.create_user(username="othercredits")
    for owner, year in [(user, 2023), (other, 2024), (user, 2025)]:
        AnnualWrapped.objects.create(user=owner, year=year, period_end=CUTOFF.date(),
                                     data={"activity_count": 1, "active_days": 1})
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2025]))
    closing = page.content.split(b'class="scene closing"', 1)[1].split(b'class="scene finale"', 1)[0]
    assert b"2026" in closing
    assert b"2023 Wrapped" in closing and b"2024 Wrapped" not in closing
    assert b"closing-star" in closing
    assert b"2023 Wrapped" not in client.get(reverse("wrapped_year", args=[2023])).content


def test_card_uses_snapshot_and_escapes_titles(client, django_user_model):
    user = django_user_model.objects.create_user(username="share")
    favorite = {
        "title": "</script><script>unexpected()</script>",
        "label": "Most-watched show",
        "value": "5 episodes",
        "notes": "private text",
    }
    AnnualWrapped.objects.create(
        user=user,
        year=2025,
        period_end=CUTOFF.date(),
        data={
            "activity_count": 5,
            "active_days": 3,
            "estimated_minutes": 121,
            "favorites": [favorite],
            "habits": {"name": "Early Bird"},
            "series": {"marathons": [{"title": "Show", "count": 5}]},
            "counts": [{"label": "Episodes watched", "count": 5, "top": []}],
        },
    )
    client.force_login(user)
    response = client.get(reverse("wrapped_year", args=[2025]))
    card = response.context["share_card"]
    assert b'aria-label="Share chapter"' in response.content
    assert b"Play automatically" in response.content
    assert b"Play only" in response.content
    assert b'aria-label="Card orientation"' in response.content
    assert b"Landscape" in response.content
    assert b'<template x-if="exporting">' in response.content
    assert b'aria-label="Close preview"' in response.content
    assert card["total"] == "2h 01min"
    assert card["profile"] == "Early Bird"
    assert response.context["opening_title"] == "in mornings"
    assert b'class="habit-clock"' not in response.content
    assert b"Hey, share" in response.content
    assert b"Share my year" in response.content
    assert b"closing-tile tv" in response.content
    assert b"Include my profile photo" not in response.content
    assert card["episodes"] == 5
    assert "notes" not in card["favorites"][0]
    assert b"<script>unexpected()" not in response.content
    assert b"Yamtrack-Wrapped-2025.png" in response.content
    assert b"What you enjoyed" not in response.content


def test_personal_cover_uses_current_account_without_changing_snapshot(client, django_user_model):
    user = django_user_model.objects.create_user(username="listener", first_name="Sam <Test>")
    original = {"activity_count": 1, "active_days": 1}
    recap = AnnualWrapped.objects.create(user=user, year=2025, period_end=CUTOFF.date(), data=original)
    photo = ProfilePhoto.objects.create(user=user, jpeg=b"private")
    client.force_login(user)
    page = client.get(reverse("wrapped_year", args=[2025]))
    assert page.context["opening_title"] == "in media"
    assert b"Hey, Sam &lt;Test&gt;" in page.content
    assert page.content.count(b"Include my profile photo") == 2
    opening = page.content.split(b'class="wrap-welcome"')[1].split(b"</h1>")[0]
    assert reverse("profile_photo", args=[photo.version]).encode() in opening
    for private in (user.first_name, user.username, str(photo.version)):
        assert private not in str(page.context["share_card"])
    recap.refresh_from_db()
    assert recap.data == original


def test_chapter_position_is_private_and_bound_to_edition(client, django_user_model):
    owner = django_user_model.objects.create_user(username="reader")
    other = django_user_model.objects.create_user(username="guest")
    recap = AnnualWrapped.objects.create(
        user=owner, year=2026, period_end=CUTOFF.date() - timedelta(days=1),
        data={"activity_count": 1, "active_days": 1},
    )
    url = reverse("wrapped_position", args=[2026])
    revision = recap_version(recap)
    payload = {"revision": revision, "index": 2, "count": 5}
    client.force_login(other)
    assert client.post(url, payload).status_code == 404
    client.force_login(owner)
    assert client.post(url, {**payload, "index": 5}).status_code == 400
    assert client.post(url, payload).status_code == 204
    page = client.get(reverse("wrapped_year", args=[2026]))
    assert f'data-position="{revision}:5:2"'.encode() in page.content
    assert client.post(url, {**payload, "index": 4}).status_code == 204
    recap.refresh_from_db()
    assert recap.reading_position == f"{revision}:5:0"
    recap.data["activity_count"] = 2
    recap.save()
    assert client.post(url, payload).status_code == 409
    recap.is_preview = True
    recap.save()
    assert client.post(url, payload).status_code == 404
    assert b"data-endpoint=" not in client.get(reverse("wrapped_year", args=[2026])).content


def test_wrapped_is_private_and_serves_saved_snapshots(client, django_user_model):
    user = django_user_model.objects.create_user(username="owner")
    other = django_user_model.objects.create_user(username="other")
    AnnualWrapped.objects.create(
        user=user,
        year=2025,
        period_end=CUTOFF.date(),
        data={
            "activity_count": 1,
            "active_days": 1,
            "counts": [{"label": "Private marker", "count": 1}],
        },
    )
    url = reverse("wrapped_year", args=[2025])
    assert client.get(url).status_code == 302
    client.force_login(other)
    assert client.get(url).status_code == 404
    client.force_login(user)
    with patch(
        "app.wrapped._build_summary",
        side_effect=AssertionError("aggregated during request"),
    ):
        response = client.get(url)
    assert response.status_code == 200
    assert "private" in response.headers["Cache-Control"]
    assert b"Private marker" in response.content
    assert b'data-resume="' in response.content
    assert b"How your year unfolded" not in response.content


def test_queue_resumes_missing_snapshots_without_regenerating_published_ones(
    django_user_model,
):
    joined = datetime(2026, 1, 1, tzinfo=MADRID)
    eligible = django_user_model.objects.create_user(
        username="eligible", date_joined=joined
    )
    published = django_user_model.objects.create_user(
        username="published", date_joined=joined
    )
    django_user_model.objects.create_user(username="late", date_joined=CUTOFF)
    django_user_model.objects.create_user(
        username="demo", date_joined=joined, is_demo=True
    )
    for user in (eligible, published):
        AnnualWrapped.objects.create(
            user=user,
            year=2026,
            period_end=(CUTOFF - timedelta(days=1)).date(),
            is_preview=user == eligible,
            data={},
        )
    with (
        timezone.override(MADRID),
        patch.object(timezone, "now", return_value=CUTOFF.astimezone(UTC)),
        patch("app.tasks.generate_annual_wrapped.delay") as enqueue,
    ):
        queue_annual_wrapped()
        enqueue.assert_called_once_with(eligible.pk, 2026)
