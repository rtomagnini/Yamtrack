from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.library_search import suggestions
from app.models import TV, Book, Game, Item, ItemMetadataOverride, Movie, Sources
from app.tests.test_views import _create_home_season


class LibrarySearchTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alice", hide_from_search=False)
        self.other = get_user_model().objects.create_user(username="bob")
        self.client.force_login(self.user)
        self.url = reverse("library_suggestions")
        self.game = Item.objects.create(title="Show", media_id="1", media_type="game", source="manual")
        Game.objects.bulk_create([Game(user=self.user, item=self.game, progress=65)])
        movie = Item.objects.create(title="Private show", media_id="2", media_type="movie", source="manual")
        Movie.objects.bulk_create([Movie(user=self.other, item=movie)])

    def test_global_results_include_progress_without_other_users(self):
        _create_home_season(self.user, "55", [1, 2, 3], watched=(1, 3))
        with self.assertNumQueries(2):
            rows = suggestions(self.user, "show", "all")
        self.assertEqual([row["type"] for row in rows], ["game", "tv", "season"])
        self.assertEqual([row["progress"] for row in rows], ["1h 05min", "2 episodes", "2 episodes"])
        self.assertIn("/season/1", rows[-1]["url"])

    def test_category_preferences_and_personal_titles(self):
        ItemMetadataOverride.objects.create(user=self.user, item=self.game, title="Personal", image="/mine.jpg")
        response = self.client.get(self.url, {"q": "personal", "media_type": "game"})
        self.assertEqual(response.json()["results"][0]["image"], "/mine.jpg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(suggestions(self.other, "personal", "all"), [])
        self.user.hide_from_search = True
        self.user.game_enabled = False
        self.assertEqual(suggestions(self.user, "show", "all"), [])

    def test_latest_tracking_and_book_percentage(self):
        item = Item.objects.create(title="Show book", media_id="9", media_type="book", source="manual")
        Book.objects.bulk_create([
            Book(user=self.user, item=item, progress=100),
            Book(user=self.user, item=item, progress=23),
        ])
        results = suggestions(self.user, "show", "all")
        self.assertEqual([row["progress"] for row in results], ["1h 05min", "23%"])

    def test_short_queries_and_unknown_types(self):
        for params in ({"q": "s"}, {"q": "show", "media_type": "unknown"}):
            self.assertEqual(self.client.get(self.url, params).json()["results"], [])

    def test_video_only_from_followed_channels(self):
        channel = Item.objects.create(title="Channel", media_id="33", media_type="youtube", source=Sources.YOUTUBE)
        TV.objects.bulk_create([TV(user=self.user, item=channel)])
        for media_id in ("33", "34"):
            Item.objects.create(title="Example video", media_id=media_id, media_type="episode",
                                season_number=2025, episode_number=1, source=Sources.YOUTUBE)
        results = self.client.get(self.url, {"q": "example"}).json()["results"]
        self.assertEqual(len(results), 1)
        self.assertIn("youtube-video-", results[0]["url"])
        self.assertEqual(results[0]["progress"], "Unwatched")
