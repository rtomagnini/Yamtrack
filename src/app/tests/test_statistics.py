import datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from app import statistics
from app.models import (
    TV,
    Anime,
    Episode,
    Game,
    GameSession,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)

User = get_user_model()


class StatisticsDateFilteringTests(TestCase):
    """Test the date filtering functionality in the statistics module."""

    def setUp(self):
        """Set up test data."""
        self.credentials = {"username": "testuser", "password": "testpassword"}
        self.user = get_user_model().objects.create_user(**self.credentials)

        # Create season item
        self.season_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Test TV Show",
            season_number=1,
        )

        # Create episode items
        self.episode1_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Test TV Show",
            season_number=1,
            episode_number=1,
        )

        self.episode2_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Test TV Show",
            season_number=1,
            episode_number=2,
        )

        # Create items for different date scenarios
        self.movie1_item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with start and end dates",
        )

        self.movie2_item = Item.objects.create(
            media_id="239",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with only start date",
        )

        self.movie3_item = Item.objects.create(
            media_id="240",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with only end date",
        )

        self.movie4_item = Item.objects.create(
            media_id="241",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with no dates",
        )

        self.movie5_item = Item.objects.create(
            media_id="242",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie outside date range (before)",
        )

        self.movie6_item = Item.objects.create(
            media_id="243",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie outside date range (after)",
        )

        self.movie7_item = Item.objects.create(
            media_id="244",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie partially in range (starts before, ends in range)",
        )

        self.movie8_item = Item.objects.create(
            media_id="245",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie partially in range (starts in range, ends after)",
        )

        self.season = Season.objects.create(
            user=self.user,
            item=self.season_item,
            status=Status.IN_PROGRESS.value,
            score=8.0,
        )

        # Create episodes
        self.episode1 = Episode.objects.create(
            item=self.episode1_item,
            related_season=self.season,
            end_date=datetime.datetime(2025, 1, 1, 0, 0, tzinfo=datetime.UTC),
        )

        self.episode2 = Episode.objects.create(
            item=self.episode2_item,
            related_season=self.season,
            end_date=datetime.datetime(2025, 1, 15, 0, 0, tzinfo=datetime.UTC),
        )

        # Create movies for different date scenarios
        # Case 1: Movie with both start and end dates within range
        self.movie1 = Movie.objects.create(
            user=self.user,
            item=self.movie1_item,
            status=Status.COMPLETED.value,
            score=7.5,
            start_date=datetime.datetime(2025, 2, 10, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 2, 10, 0, 0, tzinfo=datetime.UTC),
        )

        # Case 2: Movie with only start date within range
        self.movie2 = Movie.objects.create(
            user=self.user,
            item=self.movie2_item,
            status=Status.IN_PROGRESS.value,
            score=8.0,
            start_date=datetime.datetime(2025, 2, 15, 0, 0, tzinfo=datetime.UTC),
            end_date=None,
        )

        # Case 3: Movie with only end date within range
        self.movie3 = Movie.objects.create(
            user=self.user,
            item=self.movie3_item,
            status=Status.COMPLETED.value,
            score=6.5,
            start_date=None,
            end_date=datetime.datetime(2025, 2, 20, 0, 0, tzinfo=datetime.UTC),
        )

        # Case 4: Movie with no dates
        self.movie4 = Movie.objects.create(
            user=self.user,
            item=self.movie4_item,
            status=Status.PLANNING.value,
            score=None,
            start_date=None,
            end_date=None,
        )

        # Case 5: Movie with dates before range
        self.movie5 = Movie.objects.create(
            user=self.user,
            item=self.movie5_item,
            status=Status.COMPLETED.value,
            score=9.0,
            start_date=datetime.datetime(2025, 1, 10, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 1, 15, 0, 0, tzinfo=datetime.UTC),
        )

        # Case 6: Movie with dates after range
        self.movie6 = Movie.objects.create(
            user=self.user,
            item=self.movie6_item,
            status=Status.PLANNING.value,
            score=None,
            start_date=datetime.datetime(2025, 3, 10, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 3, 15, 0, 0, tzinfo=datetime.UTC),
        )

        # Case 7: Movie that starts before range but ends within range
        self.movie7 = Movie.objects.create(
            user=self.user,
            item=self.movie7_item,
            status=Status.COMPLETED.value,
            score=7.0,
            start_date=datetime.datetime(2025, 1, 25, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 2, 5, 0, 0, tzinfo=datetime.UTC),
        )

        # Case 8: Movie that starts within range but ends after range
        self.movie8 = Movie.objects.create(
            user=self.user,
            item=self.movie8_item,
            status=Status.COMPLETED.value,
            score=8.5,
            start_date=datetime.datetime(2025, 2, 25, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 3, 5, 0, 0, tzinfo=datetime.UTC),
        )

    def test_all_time_filtering(self):
        """Test when no date filtering is applied (All Time)."""
        _, media_count, consumed, _ = statistics.get_user_media(
            self.user,
            None,
            None,
        )

        # Statistics counts individual watches, with no extra row for the season.
        self.assertEqual(media_count[MediaTypes.TV.value], 2)
        self.assertEqual(media_count[MediaTypes.MOVIE.value], 6)
        self.assertEqual(media_count["total"], 8)
        self.assertEqual(consumed, 8)

    def test_date_range_filtering(self):
        """Test filtering with a specific date range."""
        start_date = datetime.datetime(2025, 2, 1, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 28, 0, 0, tzinfo=datetime.UTC)

        user_media, media_count, consumed, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        # Use the same watch dates as the timeline and the activity calendar.
        self.assertEqual(media_count[MediaTypes.TV.value], 0)
        self.assertEqual(media_count[MediaTypes.MOVIE.value], 3)
        self.assertEqual(media_count["total"], 3)
        self.assertEqual(consumed, 3)
        activity = statistics.get_activity_data(self.user, start_date, end_date)
        self.assertEqual(activity["active_days"], 3)
        self.assertEqual(activity["previous"], 2)
        self.assertEqual(activity["difference"], 1)
        self.assertCountEqual(
            user_media[MediaTypes.MOVIE.value].values_list("item_id", flat=True),
            [self.movie1_item.id, self.movie3_item.id, self.movie7_item.id],
        )

    def test_both_dates_filtering(self):
        """Test filtering for media with both start and end dates."""
        # Test case where media has both dates within range
        start_date = datetime.datetime(2025, 2, 5, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 15, 0, 0, tzinfo=datetime.UTC)

        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should include movie1 (dates in range) and movie7 (overlaps)
        self.assertIn(self.movie1_item.id, movie_ids)
        self.assertIn(self.movie7_item.id, movie_ids)

        # Should exclude movie5 (before range) and movie6 (after range)
        self.assertNotIn(self.movie5_item.id, movie_ids)
        self.assertNotIn(self.movie6_item.id, movie_ids)

    def test_start_date_only_filtering(self):
        """Test filtering for media with only start date."""
        start_date = datetime.datetime(2025, 2, 10, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 20, 0, 0, tzinfo=datetime.UTC)

        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Starting a movie does not register a watch.
        self.assertNotIn(self.movie2_item.id, movie_ids)

        # Create a movie with start date outside range
        outside_item = Item.objects.create(
            media_id="246",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with start date outside range",
        )

        Movie.objects.create(
            user=self.user,
            item=outside_item,
            status=Status.IN_PROGRESS.value,
            start_date=datetime.datetime(2025, 3, 1, 0, 0, tzinfo=datetime.UTC),
            end_date=None,
        )

        # Re-run the query
        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should not include the movie with start date outside range
        self.assertNotIn(outside_item.id, movie_ids)

    def test_end_date_only_filtering(self):
        """Test filtering for media with only end date."""
        start_date = datetime.datetime(2025, 2, 10, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 20, 0, 0, tzinfo=datetime.UTC)

        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should include movie3 (end date in range)
        self.assertIn(self.movie3_item.id, movie_ids)

        # Create a movie with end date outside range
        outside_item = Item.objects.create(
            media_id="247",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie with end date outside range",
        )

        Movie.objects.create(
            user=self.user,
            item=outside_item,
            status=Status.COMPLETED.value,
            start_date=None,
            end_date=datetime.datetime(2025, 3, 1, 0, 0, tzinfo=datetime.UTC),
        )

        # Re-run the query
        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should not include the movie with end date outside range
        self.assertNotIn(outside_item.id, movie_ids)

    def test_no_dates_filtering(self):
        """Test that media with no dates is excluded from date-filtered results."""
        start_date = datetime.datetime(2025, 2, 1, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 28, 0, 0, tzinfo=datetime.UTC)

        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should exclude movie4 (no dates)
        self.assertNotIn(self.movie4_item.id, movie_ids)

        # A planned movie has no watch even in All Time.
        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            None,
            None,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]
        self.assertNotIn(self.movie4_item.id, movie_ids)

    def test_overlapping_ranges(self):
        """Test media with date ranges that overlap with the filter range."""
        start_date = datetime.datetime(2025, 2, 1, 0, 0, tzinfo=datetime.UTC)
        end_date = datetime.datetime(2025, 2, 28, 0, 0, tzinfo=datetime.UTC)

        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Should include movie7 (starts before range, ends in range)
        self.assertIn(self.movie7_item.id, movie_ids)

        # Movie 8 was finished after the interval.
        self.assertNotIn(self.movie8_item.id, movie_ids)

        # Create a movie that completely spans the range
        spanning_item = Item.objects.create(
            media_id="248",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Movie that spans the entire range",
        )

        Movie.objects.create(
            user=self.user,
            item=spanning_item,
            status=Status.COMPLETED.value,
            start_date=datetime.datetime(2025, 1, 15, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 3, 15, 0, 0, tzinfo=datetime.UTC),
        )

        # Re-run the query
        user_media, _, _, _ = statistics.get_user_media(
            self.user,
            start_date,
            end_date,
        )

        movie_ids = [m.item.id for m in user_media[MediaTypes.MOVIE.value]]

        # Spanning the interval does not record a watch within it.
        self.assertNotIn(spanning_item.id, movie_ids)


class StatisticsTests(TestCase):
    """Test the statistics module functions."""

    def setUp(self):
        """Set up test data."""
        self.credentials = {"username": "testuser", "password": "testpassword"}
        self.user = get_user_model().objects.create_user(**self.credentials)

        # Create season item
        self.season_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Test TV Show",
            season_number=1,
        )

        # Create episode items
        self.episode1_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Test TV Show",
            season_number=1,
            episode_number=1,
        )

        self.episode2_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Test TV Show",
            season_number=1,
            episode_number=2,
        )

        self.movie_item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
        )

        self.anime_item = Item.objects.create(
            media_id="437",
            source=Sources.MAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Test Anime",
        )

        self.season = Season.objects.create(
            user=self.user,
            item=self.season_item,
            status=Status.IN_PROGRESS.value,
            score=8.0,
        )

        # Create episodes
        self.episode1 = Episode.objects.create(
            item=self.episode1_item,
            related_season=self.season,
            end_date=datetime.datetime(2025, 1, 1, 0, 0, tzinfo=datetime.UTC),
        )

        self.episode2 = Episode.objects.create(
            item=self.episode2_item,
            related_season=self.season,
            end_date=datetime.datetime(2025, 1, 15, 0, 0, tzinfo=datetime.UTC),
        )

        # Create a movie with different dates
        self.movie = Movie.objects.create(
            user=self.user,
            item=self.movie_item,
            status=Status.PLANNING.value,
            score=7.5,
            start_date=datetime.datetime(2025, 2, 1, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 2, 1, 0, 0, tzinfo=datetime.UTC),
        )

        # Create an anime with different dates
        self.anime = Anime.objects.create(
            user=self.user,
            item=self.anime_item,
            status=Status.COMPLETED.value,
            score=None,
            start_date=datetime.datetime(2025, 3, 1, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2025, 3, 31, 0, 0, tzinfo=datetime.UTC),
        )

    def test_get_media_type_distribution(self):
        """Test the get_media_type_distribution function."""
        media_count = {
            "total": 3,
            MediaTypes.TV: 1,
            MediaTypes.MOVIE: 1,
            MediaTypes.ANIME: 1,
            MediaTypes.BOOK: 0,  # Should be excluded
        }

        chart_data = statistics.get_media_type_distribution(media_count)

        # Check structure
        self.assertIn("labels", chart_data)
        self.assertIn("datasets", chart_data)
        self.assertEqual(len(chart_data["datasets"]), 1)
        self.assertIn("data", chart_data["datasets"][0])
        self.assertIn("backgroundColor", chart_data["datasets"][0])

        # Check content
        self.assertEqual(len(chart_data["labels"]), 3)  # 3 media types with count > 0
        self.assertEqual(len(chart_data["datasets"][0]["data"]), 3)
        self.assertEqual(len(chart_data["datasets"][0]["backgroundColor"]), 3)

        # Book should be excluded (count = 0)
        self.assertNotIn("Book", chart_data["labels"])

    def test_get_status_distribution(self):
        """Test the get_status_distribution function."""
        # Create user_media dict with our test objects
        user_media = {
            MediaTypes.TV.value: TV.objects.filter(user=self.user),
            MediaTypes.MOVIE.value: Movie.objects.filter(user=self.user),
            MediaTypes.ANIME.value: Anime.objects.filter(user=self.user),
        }

        status_distribution = statistics.get_status_distribution(user_media)

        # Check structure
        self.assertIn("labels", status_distribution)
        self.assertIn("datasets", status_distribution)
        self.assertIn("total_completed", status_distribution)

        # Check content
        self.assertEqual(len(status_distribution["labels"]), 3)  # 3 media types
        self.assertEqual(
            len(status_distribution["datasets"]),
            len(Status.values),
        )  # All statuses

        # Check total completed count
        self.assertEqual(
            status_distribution["total_completed"],
            1,
        )  # Only anime is completed

        # Check individual status counts
        completed_dataset = next(
            d
            for d in status_distribution["datasets"]
            if d["label"] == Status.COMPLETED.value
        )
        in_progress_dataset = next(
            d
            for d in status_distribution["datasets"]
            if d["label"] == Status.IN_PROGRESS.value
        )
        planning_dataset = next(
            d
            for d in status_distribution["datasets"]
            if d["label"] == Status.PLANNING.value
        )

        self.assertEqual(completed_dataset["total"], 1)  # Anime
        self.assertEqual(in_progress_dataset["total"], 1)  # TV
        self.assertEqual(planning_dataset["total"], 1)  # Movie

    def test_get_status_pie_chart_data(self):
        """Test the get_status_pie_chart_data function."""
        # Create sample status distribution
        status_distribution = {
            "labels": ["TV", "Movie", "Anime"],
            "datasets": [
                {
                    "label": Status.COMPLETED.value,
                    "data": [1, 0, 0],
                    "background_color": "#10b981",
                    "total": 1,
                },
                {
                    "label": Status.IN_PROGRESS.value,
                    "data": [0, 1, 0],
                    "background_color": "#6366f1",
                    "total": 1,
                },
                {
                    "label": Status.PLANNING.value,
                    "data": [0, 0, 1],
                    "background_color": "#3b82f6",
                    "total": 1,
                },
                {
                    "label": Status.PAUSED.value,
                    "data": [0, 0, 0],
                    "background_color": "#f97316",
                    "total": 0,
                },
            ],
            "total_completed": 1,
        }

        chart_data = statistics.get_status_pie_chart_data(status_distribution)

        # Check structure
        self.assertIn("labels", chart_data)
        self.assertIn("datasets", chart_data)
        self.assertEqual(len(chart_data["datasets"]), 1)
        self.assertIn("data", chart_data["datasets"][0])
        self.assertIn("backgroundColor", chart_data["datasets"][0])

        # Check content - should only include statuses with count > 0
        self.assertEqual(len(chart_data["labels"]), 3)
        self.assertEqual(len(chart_data["datasets"][0]["data"]), 3)
        self.assertEqual(len(chart_data["datasets"][0]["backgroundColor"]), 3)

        # PAUSED status should be excluded (total = 0)
        self.assertNotIn(Status.PAUSED.value, chart_data["labels"])

    def test_get_score_distribution(self):
        """Test the get_score_distribution function."""
        TV.objects.filter(user=self.user).update(score=8.5)

        # Create user_media dict with our test objects
        user_media = {
            MediaTypes.TV.value: TV.objects.filter(user=self.user),
            MediaTypes.MOVIE.value: Movie.objects.filter(user=self.user),
            MediaTypes.ANIME.value: Anime.objects.filter(user=self.user),
        }

        score_distribution, top_rated = statistics.get_score_distribution(user_media)

        # Check structure
        self.assertIn("labels", score_distribution)
        self.assertIn("datasets", score_distribution)
        self.assertIn("average_score", score_distribution)
        self.assertIn("total_scored", score_distribution)

        # Check content
        self.assertEqual(len(score_distribution["labels"]), 11)  # Scores 0-10
        self.assertEqual(len(score_distribution["datasets"]), 3)  # 3 media types

        # Check average score and total scored
        self.assertEqual(
            score_distribution["total_scored"],
            2,
        )  # TV and Movie have scores
        self.assertEqual(score_distribution["average_score"], 8.0)  # (8.5 + 7.5) / 2

        # Check top rated
        self.assertEqual(
            len(top_rated),
            2,
        )  # Only 2 items have scores
        self.assertEqual(
            top_rated[0].score,
            8.5,
        )  # TV should be first
        self.assertEqual(
            top_rated[1].score,
            7.5,
        )  # Movie should be second

    def test_get_status_color(self):
        """Test the get_status_color function."""
        # Test all status colors
        for status in Status.values:
            color = statistics.get_status_color(status)
            self.assertIsNotNone(color)
            self.assertTrue(color.startswith("#"))

        # Test unknown status
        unknown_color = statistics.get_status_color("unknown")
        self.assertEqual(unknown_color, "rgba(201, 203, 207)")

    def test_get_timeline(self):
        """Test the get_timeline function."""
        user_media, _, _, _ = statistics.get_user_media(self.user, None, None)
        timeline = statistics.get_timeline(user_media, user=self.user)

        # Check structure - should be a dict with month-year keys
        self.assertIsInstance(timeline, dict)

        # Check content
        self.assertIn("January 2025", timeline)  # Two episodes
        self.assertIn("February 2025", timeline)  # Movie on Feb 1
        self.assertIn("March 2025", timeline)  # Anime starts on Mar 1

        # Check items in each month
        self.assertEqual(len(timeline["January 2025"]), 2)  # Episodes
        self.assertEqual(len(timeline["February 2025"]), 1)  # Movie
        self.assertEqual(len(timeline["March 2025"]), 1)  # Anime

        # Check sorting - should be in chronological order
        months = list(timeline.keys())
        self.assertEqual(months[0], "March 2025")  # Most recent first
        self.assertEqual(months[1], "February 2025")
        self.assertEqual(months[2], "January 2025")

    def test_timeline_fetches_movie_items_in_one_query(self):
        from app.metadata import user_overrides

        user_overrides(self.user)
        Movie.objects.bulk_create([
            Movie(user=self.user, item=self.movie.item, end_date=self.movie.end_date)
            for _ in range(5)
        ])
        movies = Movie.objects.filter(user=self.user, end_date__isnull=False)
        with self.assertNumQueries(1):
            timeline = statistics.get_timeline({"movie": movies}, user=self.user)
        self.assertEqual(len(timeline["February 2025"]), 6)

    def test_timeline_keeps_game_sessions_after_an_earlier_movie(self):
        start = datetime.datetime(2025, 2, 1, tzinfo=datetime.UTC)
        end = start + datetime.timedelta(hours=23, minutes=59)
        Movie.objects.filter(pk=self.movie.pk).update(end_date=start + datetime.timedelta(hours=9))
        item = Item.objects.create(
            title="Test Game", media_id="7", media_type=MediaTypes.GAME.value,
            source=Sources.MANUAL.value,
        )
        game, = Game.objects.bulk_create([
            Game(user=self.user, item=item, status=Status.IN_PROGRESS.value),
        ])
        GameSession.objects.bulk_create([
            GameSession(game=game, minutes=minutes, session_date=start + datetime.timedelta(hours=hour))
            for minutes, hour in ((30, 11), (20, 16), (40, 25))
        ])

        user_media, counts, _, _ = statistics.get_user_media(self.user, start, end)
        timeline = statistics.get_timeline(user_media, start, end, user=self.user)
        sessions = [
            entry.runtime
            for entries in timeline.values()
            for entry in entries
            if getattr(entry, "media_type", None) == "game_session"
        ]
        self.assertEqual(counts[MediaTypes.GAME.value], 2)
        self.assertEqual(sessions, [20, 30])

    def test_activity_calendar_matches_consumption_summary(self):
        start = datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC)
        end = datetime.datetime(2025, 1, 1, 23, 59, tzinfo=datetime.UTC)
        _, _, summary_count, _ = statistics.get_user_media(self.user, start, end)

        calendar = statistics.get_activity_data(self.user, start, end)
        weeks = calendar["calendar_weeks"]
        days = {day["date"]: day for week in weeks for day in week}

        self.assertTrue(all(len(week) == 7 for week in weeks))
        self.assertEqual(weeks[0][0]["date"], "2024-09-30")
        self.assertEqual(weeks[-1][-1]["date"], "2025-01-05")
        self.assertEqual(days["2025-01-01"]["count"], summary_count)
        self.assertEqual(summary_count, 1)
        self.assertEqual(days["2024-09-30"]["count"], 0)

    @patch("app.statistics.timezone.localdate", return_value=datetime.date(2025, 1, 2))
    @patch("app.statistics.get_daily_consumption")
    def test_activity_calendar_scales_visible_counts(self, mock_daily_consumption, _mock_today):
        dates = [datetime.date(2024, 12, 30) + datetime.timedelta(days=i) for i in range(5)]
        mock_daily_consumption.return_value = dict(zip(dates, (12, 20, 25, 36, 100), strict=True))
        start = datetime.datetime(2025, 1, 2, tzinfo=datetime.UTC)
        end = datetime.datetime(2025, 1, 2, 23, 59, tzinfo=datetime.UTC)

        calendar = statistics.get_activity_data(self.user, start, end)
        week = calendar["calendar_weeks"][-1]

        self.assertEqual([day["level"] for day in week[:4]], [1, 2, 3, 4])
        self.assertEqual(calendar["max_items"], 36)
        self.assertTrue(week[4]["future"])
        self.assertEqual(calendar["stats"]["current_streak"], 4)

    @patch("app.statistics.get_daily_consumption")
    def test_activity_comparison_includes_empty_months_and_previous_boundaries(self, daily):
        start = datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC)
        end = datetime.datetime(2025, 3, 31, 23, 59, tzinfo=datetime.UTC)
        daily.return_value = {
            datetime.date(2024, 10, 2): 99,
            datetime.date(2024, 10, 3): 2,
            datetime.date(2024, 12, 31): 3,
            datetime.date(2025, 1, 1): 4,
            datetime.date(2025, 3, 31): 7,
            datetime.date(2025, 4, 1): 99,
        }
        activity = statistics.get_activity_data(self.user, start, end)
        self.assertEqual(activity["previous"], 5)
        self.assertEqual(activity["difference"], 6)
        self.assertEqual(activity["active_days"], 2)
        self.assertEqual([n for _, n in activity["patterns"][-1][1]], [4, 0, 7])

    def test_calculate_day_of_week_stats(self):
        """Compare real session minutes by local weekday, including a midnight crossing."""
        from django.utils import timezone

        start = datetime.datetime(2025, 6, 1, tzinfo=datetime.UTC)
        end = start + datetime.timedelta(days=2)
        item = Item.objects.create(title="Playing", media_id="77", media_type="game", source="manual")
        game, = Game.objects.bulk_create([Game(user=self.user, item=item)])
        self.assertEqual(statistics.calculate_day_of_week_stats(self.user, start, end), (None, 0))
        GameSession.objects.bulk_create([
            GameSession(game=game, minutes=minutes, session_date=start + datetime.timedelta(hours=hour))
            for minutes, hour in ((30, 8), (60, 23), (20, 52))
        ])
        with timezone.override("Europe/Madrid"):
            self.assertEqual(statistics.calculate_day_of_week_stats(self.user, start, end), ("Monday", 67))

    def test_trend_and_leaders_include_manga_and_sessions_with_missing_time(self):
        from app.models import Manga, MangaSession

        start = datetime.datetime(2025, 6, 1, tzinfo=datetime.UTC)
        end = start + datetime.timedelta(days=1, microseconds=-1)
        item = Item.objects.create(title="Reading", media_id="78", media_type="manga", source="manual")
        manga, = Manga.objects.bulk_create([Manga(user=self.user, item=item)])
        MangaSession.objects.bulk_create([
            MangaSession(manga=manga, chapter_number=index, minutes=minutes,
                         session_date=start + datetime.timedelta(hours=hour))
            for index, (minutes, hour) in enumerate(((45, -1), (12, 0), (0, 10), (15, 20), (35, 24)), 1)
        ])
        chart = statistics.get_watch_time_timeseries(self.user, start, end)
        self.assertEqual(chart["previous_minutes"], 45)
        self.assertEqual(chart["activities"][-1], 3)
        self.assertEqual(chart["datasets"][0]["data"][-1], 27)
        self.assertEqual(len(chart["labels"]), 30)
        leaders = statistics.get_time_leaders(self.user, start, end)
        self.assertEqual(leaders, [{"item": item, "minutes": 27}])

    def test_calculate_streaks(self):
        """Test the calculate_streaks function."""
        # Create sample date counts
        today = datetime.date(2025, 3, 31)
        yesterday = today - datetime.timedelta(days=1)
        two_days_ago = today - datetime.timedelta(days=2)

        # Test current streak
        date_counts = {
            today: 1,
            yesterday: 2,
            two_days_ago: 3,
            datetime.date(2025, 3, 27): 0,
            datetime.date(2025, 3, 26): 1,
            datetime.date(2025, 3, 25): 1,
            datetime.date(2025, 3, 24): 1,
            datetime.date(2025, 3, 23): 1,
            datetime.date(2025, 3, 22): 0,
            datetime.date(2025, 3, 21): 1,
        }

        current_streak, longest_streak = statistics.calculate_streaks(
            date_counts,
            today,
        )

        # Current streak should be 3 (today, yesterday, two days ago)
        self.assertEqual(current_streak, 3)
        # Longest streak should be 4 (Mar 23-26)
        self.assertEqual(longest_streak, 4)

        # Test no current streak
        date_counts = {
            yesterday: 2,
            two_days_ago: 3,
            datetime.date(2025, 3, 27): 0,
            datetime.date(2025, 3, 26): 1,
        }

        current_streak, longest_streak = statistics.calculate_streaks(
            date_counts,
            today,
        )

        # No activity today, so current streak is 0
        self.assertEqual(current_streak, 0)
        # Longest streak should be 2 (Mar 29-30)
        self.assertEqual(longest_streak, 2)

        # Test empty data
        empty_counts = {}
        current_streak, longest_streak = statistics.calculate_streaks(
            empty_counts,
            today,
        )
        self.assertEqual(current_streak, 0)
        self.assertEqual(longest_streak, 0)
