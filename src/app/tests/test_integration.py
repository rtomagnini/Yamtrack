import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from app.models import TV, Game, Item, Manga, MediaTypes, Season, Sources, Status
from app.tests.test_views import _create_home_season
from events.models import Event


class IntegrationTest(StaticLiveServerTestCase):
    """Integration tests for the application."""

    @classmethod
    def setUpClass(cls):
        """Set up the test class."""
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        # use headless=False, slow_mo=200 to see the browser
        cls.browser = cls.playwright.chromium.launch()
        cls.page = cls.browser.new_page()

    def setUp(self):
        """Set up test data for CustomList model."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.page.goto(f"{self.live_server_url}/")
        self.page.get_by_placeholder("Enter your username").fill(
            self.credentials["username"],
        )
        self.page.get_by_placeholder("Enter your password").fill(
            self.credentials["password"],
        )
        self.page.get_by_role("button", name="Sign in").click()

    @classmethod
    def tearDownClass(cls):
        """Tear down the test class."""
        super().tearDownClass()
        cls.browser.close()
        cls.playwright.stop()

    def test_appearance_preferences(self):
        with self.browser.new_context(viewport={"width": 320, "height": 720}) as context:
            context.add_cookies(self.page.context.cookies())
            page = context.new_page()
            url = self.live_server_url + reverse("appearance")
            page.goto(url)
            root = page.locator("html")
            expect(root).to_have_attribute("data-theme", "dark")
            expect(page.locator("#appearance")).to_be_visible()
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.locator(".preview-light").click()
            page.locator("label").filter(has_text="Large").first.click()
            page.locator(".appearance-choices label").filter(has_text="Compact").click()
            page.get_by_role("switch").click()
            page.locator(".accent-options label").nth(1).click()
            page.goto(self.live_server_url + reverse("account"))
            expect(root).to_have_attribute("data-theme", "light")
            expect(root).to_have_attribute("data-poster", "large")
            expect(root).to_have_attribute("data-density", "compact")
            expect(root).to_have_attribute("data-motion", "off")
            expect(root).to_have_attribute("data-tinted", "")
            page.goto(url)
            page.locator(".preview-amoled").click()
            expect(root).to_have_attribute("data-theme", "amoled")
            page.get_by_role("button", name="Restore defaults").click()
            page.reload()
            expect(root).to_have_attribute("data-theme", "dark")
            expect(root).to_have_attribute("data-poster", "standard")
            expect(root).to_have_attribute("data-motion", "auto")
            expect(root).not_to_have_attribute("data-tinted", "")

    def test_spotify_multiple_history_files(self):
        page = self.page
        page.goto(self.live_server_url + reverse("import_data"))
        panel = page.locator("#spotify-history")
        row = b'[{"ts":"2026-01-01T10:00:00Z","ms_played":60000,"master_metadata_track_name":"Song"}]'
        panel.locator("input[type=file]").set_input_files([
            {"name": name, "mimeType": "application/json", "buffer": row}
            for name in ("first.json", "again.json")
        ])
        panel.get_by_role("button", name="Import history").click()
        expect(panel.locator("li").last).to_contain_text("0 added · 1 duplicates", timeout=15000)
        expect(panel.locator("li").first).to_contain_text("1 added")
        panel.get_by_text("Refresh totals").click()
        expect(panel).to_contain_text("0 h 1 min")
        panel.get_by_text("Music statistics").click()
        music = page.locator("#music")
        expect(music).to_be_visible()
        music.get_by_role("button", name="Time", exact=True).click()
        expect(music.locator(".music-tops:visible")).to_contain_text("1 min 00 s")
        music.get_by_label("Listening time grouped by").select_option("hours")
        expect(music.locator(".music-bars:visible > div")).to_have_count(24)
        timeline = page.locator("#media-timeline")
        timeline.get_by_text("Music by day", exact=False).click()
        timeline.locator("details details summary").first.click()
        expect(timeline.get_by_text("Song", exact=True)).to_be_visible()

    def test_statistics_metric_switch_and_calendar_navigation(self):
        page = self.page
        series = {
            "labels": ["2026-01-01", "2026-01-02"],
            "datasets": [{"label": "Time", "data": [120, 30]}],
            "activities": [1, 4], "group": "day", "previous_minutes": 0,
        }
        with patch("app.statistics.get_watch_time_timeseries", return_value=series):
            page.goto(self.live_server_url + reverse("statistics"))
        canvas = page.locator("#watchTimeChart")
        for metric in ("activities", "time") * 3:
            canvas.hover()
            page.locator(f'input[name="trend-metric"][value="{metric}"]').check()
            ticks, taller = canvas.evaluate("""canvas => {
                const chart = Chart.getChart(canvas);
                const [first, second] = chart.getDatasetMeta(0).data;
                const ratio = chart.currentDevicePixelRatio;
                const y = (first.y + second.y) / 2;
                const alpha = bar => chart.ctx.getImageData(bar.x * ratio, y * ratio, 1, 1).data[3];
                return [chart.scales.y.ticks.map(t => t.label), alpha(first) > alpha(second)];
            }""")
            assert ("min" in ticks[0]) == (metric == "time")
            assert taller == (metric == "time")
        last = page.locator(".activity-calendar a").last
        last.focus()
        page.keyboard.press("ArrowLeft")
        day = page.locator(".activity-calendar a:focus").get_attribute("data-day")
        page.keyboard.press("Enter")
        expect(page).to_have_url(self.live_server_url + reverse("statistics") +
                                 f"?start-date={day}&end-date={day}#media-timeline")
        page.locator(".stats-range > button").click()
        page.get_by_text("All Time", exact=True).click()
        expect(page).to_have_url(self.live_server_url + reverse("statistics") + "?start-date=all&end-date=all")

    def test_global_search_shortcut_and_recents(self):
        _create_home_season(self.user, "55", [1, 2], watched=(1,))
        page = self.page
        page.goto(self.live_server_url + reverse("home"))
        page.get_by_role("combobox", name="Media type").select_option("movie")
        page.keyboard.press("Control+k")
        query = page.get_by_role("searchbox", name="Search query")
        expect(query).to_be_focused()
        query.fill("Show 55")
        results = page.locator("#search-suggestions a")
        expect(results).to_have_count(2)
        expect(results.last).to_contain_text("1 episode")
        query.press("ArrowDown")
        expect(results.first).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(results.last).to_be_focused()
        page.keyboard.press("Enter")
        expect(page).to_have_url(self.live_server_url + reverse(
            "season_details", args=["manual", "55", "show-55", 1],
        ))
        page.keyboard.press("Control+k")
        page.get_by_role("button", name="Show 55", exact=True).click()
        expect(results).to_have_count(2)
        query.fill("")
        page.get_by_role("button", name="Clear recent searches").click()
        expect(page.locator("#search-suggestions")).to_be_hidden()

    def test_shortcut_help_guards_and_preference(self):
        page = self.page
        key = page.keyboard.press
        home = self.live_server_url + reverse("home")
        page.goto(home)
        trigger = page.locator("#shortcut-trigger")
        help_dialog = page.get_by_role("dialog", name="Keyboard shortcuts")
        trigger.focus()
        key("?")
        expect(help_dialog).to_be_visible()
        key("g")
        key("c")
        key("Escape")
        expect(trigger).to_be_focused()
        key("?")
        key("?")
        expect(help_dialog).to_be_hidden()
        key("Enter")
        expect(help_dialog).to_be_visible()
        key("Tab")
        key("Space")
        expect(page.locator("#quick-keys")).not_to_be_checked()
        key("Escape")
        page.reload()
        key("?")
        key("g")
        key("s")
        expect(help_dialog).to_be_hidden()
        expect(page).to_have_url(home)
        trigger.press("Enter")
        page.locator("#quick-keys").check()
        key("Escape")
        key("Control+k")
        page.keyboard.type("gh?gs")
        expect(page.locator(".app-header-search input")).to_have_value("gh?gs")
        page.locator(".app-header-search select").focus()
        key("?")
        expect(help_dialog).to_be_hidden()
        trigger.focus()
        page.evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'g', bubbles:true, isComposing:true}))")
        key("s")
        expect(page).to_have_url(home)
        for letter, route in (("s", "statistics"), ("c", "calendar"), ("h", "home")):
            key("g")
            key(letter)
            page.wait_for_url(self.live_server_url + reverse(route))
            page.wait_for_load_state()

    def test_keyboard_search_edit_and_return(self):
        season = _create_home_season(self.user, "55", [1, 2], watched=(1,))
        page = self.page
        key = page.keyboard.press
        home = self.live_server_url + reverse("home")
        page.goto(home)
        key("Control+k")
        page.keyboard.type("Show 55")
        expect(page.locator("#search-suggestions a")).to_have_count(2)
        key("ArrowDown")
        key("ArrowDown")
        key("Enter")
        button = page.locator("#detail-tracking")
        expect(button).to_be_visible()
        for _ in range(60):
            key("Tab")
            if button.evaluate("el => el === document.activeElement"):
                break
        expect(button).to_be_focused()
        key("Enter")
        dialog = page.get_by_role("dialog", name="Tracking", exact=True)
        expect(dialog.locator("[name=score]")).to_be_visible()
        expect(dialog).to_be_focused()
        key("Control+k")
        key("?")
        expect(dialog).to_be_focused()
        key("Shift+Tab")
        expect(dialog.locator(":focus")).to_have_count(1)
        key("Escape")
        expect(dialog).to_be_hidden()
        expect(button).to_be_focused()
        with page.expect_response(lambda response: "/track_modal/" in response.url):
            key("Enter")
        expect(dialog).to_be_focused()
        score = dialog.locator("[name=score]")
        expect(score).to_be_visible()
        for _ in range(10):
            key("Tab")
            if score.evaluate("el => el === document.activeElement"):
                break
        expect(score).to_be_focused()
        key("Control+a")
        key("8")
        with page.expect_navigation():
            key("Enter")
        season.refresh_from_db()
        self.assertEqual(season.score, 8)
        expect(button).to_be_visible()
        key("g")
        key("h")
        expect(page).to_have_url(home)

    def test_recommendations_keep_focus_at_scroll_boundary(self):
        item = _create_home_season(
            self.user, "2001", [1], source=Sources.TMDB.value,
        ).related_tv.item
        metadata = {
            "title": item.title, "media_id": item.media_id, "media_type": item.media_type,
            "source": item.source, "image": item.image,
        }
        recommendations = [
            {**metadata, "media_id": str(number), "title": f"Show {number}"}
            for number in range(12)
        ]
        url = reverse("media_details", args=[item.source, item.media_type, item.media_id, "show-2001"])
        page = self.page
        with patch("app.providers.services.get_media_metadata", return_value={
            **metadata, "related": {"recommendations": recommendations},
        }):
            page.goto(self.live_server_url + url)
        track = page.locator("#recommendations")
        track.focus()
        page.keyboard.press("ArrowRight")
        previous = page.get_by_role("button", name="Previous recommendations")
        expect(previous).to_be_enabled()
        expect(track).to_be_focused()
        previous.focus()
        page.keyboard.press("Enter")
        expect(previous).to_be_disabled()
        expect(track).to_be_focused()

    def test_keyboard_after_library_refresh(self):
        _create_home_season(self.user, "55", [1, 2])
        page = self.page
        page.goto(self.live_server_url + reverse("medialist", args=["tv"]))
        key = page.keyboard.press
        field = page.locator(".library-toolbar input[type=text]")
        field.focus()
        page.keyboard.type("missing")
        expect(page.locator(".media-grid .empty-state")).to_be_visible()
        key("Control+a")
        key("Backspace")
        actions = page.locator(".media-grid .media-card-actions")
        expect(actions).to_have_count(1)
        key("Tab")
        status = page.locator(".library-toolbar [x-disclosure] button").first
        expect(status).to_be_focused()
        key("Enter")
        expect(page.locator(".library-toolbar .filter-option").first).to_be_visible()
        key("Tab")
        expect(page.locator(".filter-option:focus")).to_have_count(1)
        key("Escape")
        expect(status).to_be_focused()
        expect(status).to_have_attribute("aria-expanded", "false")
        actions.focus()
        key("Enter")
        menu = page.locator(".media-card-menu[open]")
        expect(menu).to_be_visible()
        poster = page.locator(".media-grid .media-poster").bounding_box()
        bounds = menu.bounding_box()
        self.assertGreaterEqual(bounds["x"], poster["x"])
        self.assertLessEqual(bounds["x"] + bounds["width"], poster["x"] + poster["width"])
        self.assertLess(bounds["y"], poster["y"] + poster["height"])
        key("Escape")
        expect(actions).to_be_focused()
        key("?")
        expect(page.locator("#shortcut-help")).to_be_visible()
        key("Escape")
        expect(actions).to_be_focused()

    def test_header_search_and_reload_on_mobile(self):
        with self.browser.new_context(
            viewport={"width": 320, "height": 720}, is_mobile=True, has_touch=True,
        ) as context:
            context.add_cookies(self.page.context.cookies())
            page = context.new_page()
            page.goto(f"{self.live_server_url}/")
            refresh = page.get_by_role("button", name="Recargar página")
            expect(refresh).to_be_in_viewport(ratio=1)
            # Simulate the top inset of a standalone iPhone app in a headless browser.
            selector = page.locator(".app-header-media-type select")
            initial = refresh.bounding_box()
            page.evaluate("document.documentElement.style.setProperty('--safe-top', '60px')")
            shifted = refresh.bounding_box()
            self.assertEqual(shifted["y"] - initial["y"], 72)
            self.assertEqual(selector.bounding_box()["y"], shifted["y"])
            self.assertEqual(shifted["height"], initial["height"])
            page.evaluate("document.documentElement.style.removeProperty('--safe-top')")
            self.assertEqual(refresh.bounding_box()["y"], initial["y"])
            with page.expect_navigation(timeout=5000):
                refresh.tap(timeout=5000)
            expect(page).to_have_url(f"{self.live_server_url}/")

            media_type = page.get_by_role("combobox", name="Media type")
            media_type.select_option("manga")
            query = page.get_by_role("searchbox", name="Search query")
            expect(query).to_have_attribute("placeholder", "Search library...")
            query.fill("Berserk")
            search_url = f"{self.live_server_url}{reverse('search')}?q=Berserk&media_type=manga"
            page.route(search_url, lambda route: route.fulfill(body="Search received"))
            query.press("Enter")
            expect(page).to_have_url(search_url)

        tv_list = reverse("medialist", args=[MediaTypes.TV.value])
        self.page.goto(f"{self.live_server_url}{tv_list}")
        expect(self.page.get_by_title("Recargar página", exact=True)).to_have_count(1)
        expect(self.page.locator(".app-header-tools").get_by_role(
            "button", name="Recargar página",
        )).to_be_visible()

    @patch("app.providers.services.get_media_metadata", side_effect=OSError)
    def test_season_progress_edit(self, provider):
        """Track pending episodes from the Home without a page reload."""
        season = _create_home_season(
            self.user, "101", [1, 3], watched=(1, 3), source=Sources.TMDB.value,
        )
        Event.objects.bulk_create([
            Event(item=season.item, content_number=number, datetime=timezone.now())
            for number in (1, 2, 3, 4)
        ])
        self.page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
        navigations = []

        def record_navigation(frame):
            if frame == self.page.main_frame:
                navigations.append(frame.url)

        self.page.on("framenavigated", record_navigation)
        section = self.page.locator("#home-section-season")
        watch = section.get_by_role("button", name="Watch next episode")
        try:
            expect(section.get_by_text("2 / 4", exact=True)).to_be_visible()
            watch.focus()
            self.page.keyboard.press("Enter")
            expect(section.get_by_text("3 / 4", exact=True)).to_be_visible()
            expect(watch).to_be_focused()
            watch.click()
            expect(section.get_by_text("Mark this season as completed?")).to_be_visible()
            section.get_by_role("button", name="No", exact=True).click()
            expect(section).to_have_count(0)
            expect(self.page.locator("#home-empty-state").get_by_text("You're up to date")).to_be_visible()
        finally:
            self.page.remove_listener("framenavigated", record_navigation)

        self.assertEqual(navigations, [])
        provider.assert_not_called()
        self.assertEqual(
            set(season.episodes.values_list("item__episode_number", flat=True)),
            {1, 2, 3, 4},
        )

    def test_home_show_more_and_sort_without_navigation(self):
        """Retry a batch, then keep expanded sections when sorting and tracking."""
        for i in range(24):
            _create_home_season(self.user, str(2000 + i), [1, 2, 3])
        self.page.goto(f"{self.live_server_url}/?sort=recent", wait_until="domcontentloaded")
        time_origin = self.page.evaluate("performance.timeOrigin")
        grid = self.page.locator("#media-grid-season > div")
        pager = self.page.locator("#home-pager-season")
        more = pager.get_by_role("button", name="Show more TV Seasons")
        expect(grid).to_have_count(14)

        self.page.route(
            "**/*load_media_type=season*",
            lambda route: route.fulfill(status=503, body="Try again"),
            times=1,
        )
        more.click()
        expect(pager.get_by_role("alert")).to_contain_text("Could not load more")
        expect(grid).to_have_count(14)
        more.click()
        expect(grid).to_have_count(22)
        expect(pager.get_by_role("alert")).to_be_hidden()

        self.page.locator("#home-sort-button").click()
        self.page.evaluate("""() => {
          window.scrollTo(0, 60);
          document.addEventListener('htmx:beforeRequest', event => {
            if (event.detail.elt.matches('[data-home-sort-option]')) {
              window.sortScrollPosition = window.scrollY;
            }
          }, { once: true });
        }""")
        self.page.get_by_role("link", name="Title", exact=True).click()
        expect(self.page.locator("#home-sort-button")).to_have_text("Title")
        expect(self.page).to_have_url(f"{self.live_server_url}/?sort=title")
        expect(grid).to_have_count(22)
        expect(grid.first.get_by_role("link", name="Show 2000 S1")).to_be_visible()
        scroll_position = self.page.evaluate("window.sortScrollPosition")
        self.assertGreater(scroll_position, 0)
        self.page.wait_for_function("window.scrollY === window.sortScrollPosition", timeout=5000)

        grid.first.get_by_role("button", name="Watch next episode").click()
        expect(grid.first.get_by_text("1 / 3", exact=True)).to_be_visible()
        expect(grid).to_have_count(22)
        more.click()
        expect(grid).to_have_count(24)
        expect(more).to_have_count(0)

        ids = self.page.locator('[id^="progress-season-"]').evaluate_all(
            "(nodes) => nodes.map((node) => node.id)",
        )
        self.assertEqual(len(set(ids)), 24)
        self.assertEqual(self.page.evaluate("performance.timeOrigin"), time_origin)

    @override_settings(YOUTUBE_WATCH_SYNC_ENABLED=False)
    def test_swipe_watch_on_mobile(self):
        _create_home_season(self.user, "55", [1, 2, 3], watched=(1,))
        fields = {"media_id": "73", "source": "youtube", "title": "Channel"}
        channel = Item.objects.create(**fields, media_type="youtube")
        year = Item.objects.create(**fields, media_type="season", season_number=2026)
        Item.objects.create(**fields, media_type="episode", season_number=2026, episode_number=5)
        tv, = TV.objects.bulk_create([TV(user=self.user, item=channel, status=Status.IN_PROGRESS)])
        Season.objects.bulk_create([Season(user=self.user, item=year, related_tv=tv, status=Status.IN_PROGRESS)])

        with self.browser.new_context(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
        ) as context:
            context.add_cookies(self.page.context.cookies())
            page = context.new_page()
            session = context.new_cdp_session(page)

            def swipe(card, dx, dy=0, start=85):
                card.evaluate("el => el.scrollIntoView({block:'center'})")
                box = card.bounding_box()
                for step in range(7):
                    session.send("Input.dispatchTouchEvent", {
                        "type": "touchMove" if step else "touchStart",
                        "touchPoints": [{"x": start + dx * step / 6, "y": box["y"] + 85 + dy * step / 6}],
                    })
                session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

            for url, selector in [
                (reverse("season_details", args=["manual", "55", "show-55", 1]), "#season-episode-2"),
                (reverse("youtubes"), "[data-video-card]"),
                (reverse("youtube_channel_details", args=["youtube", "73", "channel"]), "[data-episode-card]"),
            ]:
                page.goto(self.live_server_url + url)
                card = page.locator(selector).first
                expect(card).to_have_attribute("data-swipe-watch", "")
                swipe(card, 156, start=25)
                swipe(card, -156, start=365)
                swipe(card, 42)
                swipe(card, 9, -64)
                expect(page.locator(".toast-undo")).to_have_count(0)
                swipe(card, 156)
                expect(page.locator(".toast-undo")).to_be_visible(timeout=5000)
                with page.expect_response(self.live_server_url + reverse("undo_watch"), timeout=5000) as undo:
                    page.locator(".toast-undo").tap()
                self.assertEqual(undo.value.status, 204, url)
                expect(card).to_have_attribute("data-swipe-watch", "")
                if selector == "#season-episode-2":
                    expect(page.locator("#season-episode-1[data-swipe-watch]")).to_have_count(0)
                    swipe(page.locator("#season-episode-3"), 156)
                    expect(page.get_by_role("heading", name="Complete Season?")).to_be_visible()
                    page.keyboard.press("Escape")

    def test_home_card_actions_support_touch_and_keyboard(self):
        _create_home_season(self.user, "2000", [1, 2, 3], watched=(1,))
        with self.browser.new_context(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
        ) as context:
            context.add_cookies(self.page.context.cookies())
            page = context.new_page()
            page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
            actions = page.get_by_role("button", name="Actions for Show 2000 S1")
            poster = page.locator("[data-media-poster-link]")
            expect(actions).to_have_attribute("aria-expanded", "false")
            expect(actions).to_have_css("opacity", "0")
            expect(actions).to_have_css("pointer-events", "none")
            poster.tap()
            expect(page).to_have_url(f"{self.live_server_url}/")
            expect(actions).to_have_css("opacity", "1")
            page.get_by_role("heading", name="In Progress").tap()
            expect(actions).to_have_css("opacity", "0")
            poster.tap()
            actions.tap()
            sheet = page.get_by_role("dialog", name="Actions for Show 2000 S1")
            expect(sheet).to_be_visible()
            sheet.evaluate("el => Promise.all(el.getAnimations().map(animation => animation.finished))")
            bounds = sheet.bounding_box()
            self.assertAlmostEqual(bounds["y"] + bounds["height"], 844, delta=1)
            sheet.get_by_role("button", name="Close actions").tap()
            expect(sheet).to_be_hidden()
            actions.tap()
            expect(page.get_by_role("button", name="Lists", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="History", exact=True)).to_be_visible()
            page.keyboard.press("Escape")
            expect(actions).to_be_focused()
            expect(page.get_by_role("button", name="Edit tracking")).to_be_hidden()

            page.keyboard.press("Enter")
            edit = page.get_by_role("button", name="Edit tracking")
            expect(edit).to_be_focused()
            page.keyboard.press("Enter")
            expect(page.get_by_label("Status", exact=True)).to_be_visible()
            page.keyboard.press("Escape")
            expect(actions).to_be_focused()
            bounds = page.get_by_role("button", name="Watch next episode").bounding_box()
            self.assertGreaterEqual(bounds["height"], 44)
            self.assertGreaterEqual(bounds["width"], 40)

            details_url = poster.evaluate("(link) => link.href")
            page.route(details_url, lambda route: route.fulfill(body="Details opened"))
            page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
            poster.tap()
            expect(page).to_have_url(f"{self.live_server_url}/")
            expect(actions).to_have_css("opacity", "1")
            poster.tap()
            expect(page).to_have_url(details_url)

    def test_media_actions_in_listings_and_tv_details(self):
        season = _create_home_season(
            self.user, "2001", [1, 2], watched=(1,), source=Sources.TMDB.value,
        )
        item = season.related_tv.item
        metadata = {
            "title": item.title,
            "media_id": item.media_id,
            "media_type": item.media_type,
            "source": item.source,
            "image": item.image,
        }
        related_season = {
            **metadata,
            "media_type": MediaTypes.SEASON.value,
            "season_number": 1,
            "season_title": "Season 1",
        }
        listing = reverse("medialist", args=[MediaTypes.TV.value])
        details = reverse("media_details", args=[item.source, item.media_type, item.media_id, "show-2001"])
        search = reverse("search") + "?media_type=tv&q=2001&layout=list"

        with (
            patch("app.providers.services.get_media_metadata", return_value={
                **metadata, "related": {"seasons": [related_season]},
            }),
            patch("app.providers.services.search", return_value={
                "results": [metadata], "page": 1, "total_pages": 1, "total_results": 1,
            }),
            self.browser.new_context(
                viewport={"width": 320, "height": 720}, is_mobile=True, has_touch=True,
            ) as context,
        ):
            context.add_cookies(self.page.context.cookies())
            page = context.new_page()
            page.goto(self.live_server_url + listing, wait_until="domcontentloaded")
            actions = page.get_by_role("button", name="Actions for Show 2001", exact=True)
            expect(actions).to_have_css("opacity", "0")
            poster = page.locator("[data-media-poster-link]")
            poster.tap()
            expect(actions).to_have_css("opacity", "1")
            expect(page).to_have_url(self.live_server_url + listing)
            poster.tap()
            expect(page).to_have_url(self.live_server_url + details)

            actions.tap()
            expect(page.get_by_role("button", name="Sync metadata")).to_be_visible()
            page.get_by_role("button", name="History", exact=True).tap()
            expect(page.get_by_role("heading", name="Activity History")).to_be_visible()
            page.keyboard.press("Escape")
            expect(actions).to_be_focused()

            season_poster = page.locator("[data-media-poster-link]")
            cover = page.locator(".media-poster > img").bounding_box()
            self.assertAlmostEqual(cover["width"] / cover["height"], 2 / 3, places=2)
            season_actions = page.get_by_role("button", name="Actions for Season 1")
            expect(season_actions).to_have_css("opacity", "0")
            season_poster.tap()
            season_actions.tap()
            expect(page.get_by_role("button", name="Add to tracker", exact=True)).to_be_visible()

            page.goto(self.live_server_url + search, wait_until="domcontentloaded")
            actions.tap()
            expect(page.get_by_role("button", name="Lists", exact=True)).to_be_visible()

    def test_tv_completed(self):
        """Complete a whole show without depending on live TMDB results."""
        show = {
            "title": "Breaking Bad", "media_id": "1396", "source": "tmdb",
            "media_type": "tv", "image": "/static/cover.jpg", "max_progress": 62,
            "related": {"seasons": []},
        }
        for number, count in enumerate((7, 13, 13, 13, 16), 1):
            season = {
                "title": show["title"], "media_id": "1396", "source": "tmdb",
                "media_type": "season", "season_number": number, "image": show["image"],
                "episodes": [{"episode_number": i} for i in range(1, count + 1)],
                "max_progress": count, "season_title": f"Season {number}",
            }
            show["related"]["seasons"].append(season)
            show[f"season/{number}"] = season
        page = self.page
        with (
            patch("app.providers.services.search", return_value={"results": [show], "total_pages": 1}),
            patch("app.providers.services.get_media_metadata", return_value=show),
            patch("app.providers.tmdb.tv_with_seasons", return_value=show),
            patch("app.providers.tmdb.fetch_season_multilingual", return_value={}),
        ):
            page.get_by_role("combobox", name="Media type").select_option("tv")
            page.get_by_role("searchbox", name="Search query").fill("breaking bad")
            page.get_by_role("searchbox", name="Search query").press("Enter")
            expect(page.get_by_role("heading", name="Search Results")).to_be_visible()
            page.locator('main a[title="Breaking Bad"]').click()
            page.locator("#detail-tracking").click()
            page.get_by_label("Status", exact=True).select_option(Status.COMPLETED.value)
            page.get_by_role("button", name="Add", exact=True).click()
            expect(page.locator(".media-tracking-status")).to_have_text("Completed")
            page.get_by_role("link", name="TV Shows", exact=True).click()
            page.get_by_role("link", name="Table View").click()
            expect(page.locator("tbody")).to_contain_text("Breaking Bad")
            show_tracker = TV.objects.get(user=self.user, item__media_id="1396")
            self.assertEqual(show_tracker.progress, 0)
            self.assertIsNone(show_tracker.end_date)

    @patch("app.providers.services.get_media_metadata", return_value={"max_progress": 100})
    def test_manga_reading_sessions_from_home(self, _provider):
        self.user.manga_enabled = True
        self.user.save(update_fields=["manga_enabled"])
        item = Item.objects.create(
            title="Reading Manga", media_id="123", media_type=MediaTypes.MANGA.value,
            source=Sources.MAL.value,
        )
        manga, = Manga.objects.bulk_create([
            Manga(user=self.user, item=item, progress=7, status=Status.IN_PROGRESS.value),
        ])
        self.page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
        card = self.page.locator("#media-grid-manga")
        increase = card.get_by_role("button", name="Increase progress")
        minutes = card.get_by_label("Reading time (minutes)")
        save = card.get_by_role("button", name="OK", exact=True)

        increase.click()
        minutes.fill("18")
        save.click()
        expect(card.get_by_text("8 Chapters", exact=True)).to_be_visible()
        increase.click()
        expect(minutes).to_be_visible()
        save.click()
        expect(card.get_by_text("9 Chapters", exact=True)).to_be_visible()

        manga.refresh_from_db()
        self.assertEqual(manga.reading_time, 18)
        self.assertEqual(
            list(manga.sessions.order_by("id").values_list("chapter_number", "minutes")),
            [(8, 18), (9, 0)],
        )
        self.page.goto(f"{self.live_server_url}{reverse('statistics')}")
        count = self.page.get_by_role("heading", name="Activities", exact=True)
        expect(count.locator("+ strong")).to_have_text("2")
        chapter = self.page.get_by_role("heading", name="Reading Manga Chapter 8")
        expect(chapter).to_be_visible()
        expect(self.page.get_by_text("Chapter 9", exact=True)).to_be_visible()
        expect(chapter.locator("..").get_by_text("18 min", exact=True)).to_be_visible()
        expect(self.page.locator("#watch-time-bars").get_by_text("18 min", exact=True)).to_be_visible()

    @patch("app.providers.services.get_media_metadata", side_effect=OSError("Provider unavailable"))
    def test_two_game_sessions_from_home_reach_the_timeline(self, provider):
        item = Item.objects.create(
            title="Session Game", media_id="123", media_type=MediaTypes.GAME.value,
            source=Sources.IGDB.value,
        )
        game, = Game.objects.bulk_create([
            Game(user=self.user, item=item, status=Status.IN_PROGRESS.value),
        ])
        self.page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
        card = self.page.locator("#media-grid-game")
        increase = card.get_by_role("button", name="Increase progress")
        minutes = card.get_by_label("Play time (minutes) *", exact=True)
        save = card.get_by_role("button", name="OK", exact=True)

        increase.click()
        save.click()
        expect(card.get_by_role("alert")).to_contain_text("Enter whole numbers")
        self.assertFalse(game.sessions.exists())
        for duration, total in (("15", "15min"), ("25", "40min")):
            if duration == "25":
                increase.click()
            minutes.fill(duration)
            save.click()
            expect(card.get_by_text(total, exact=True)).to_be_visible()

        game.refresh_from_db()
        self.assertEqual((game.play_time, game.progress), (40, 40))
        self.assertEqual(list(game.sessions.order_by("id").values_list("minutes", flat=True)), [15, 25])
        provider.assert_not_called()
        self.page.goto(f"{self.live_server_url}{reverse('statistics')}")
        for number, duration in ((1, 15), (2, 25)):
            session = self.page.get_by_role("heading", name=f"Session Game Session #{number}")
            expect(session.locator("..").get_by_text(f"{duration} min", exact=True)).to_be_visible()

    def test_season_completed(self):
        """The tracker can close a season without marking pending episodes watched."""
        season = _create_home_season(
            self.user, "101", range(1, 13), watched=(1, 2), source=Sources.TMDB.value,
        )
        watches = season.episodes.values_list("pk", "item__episode_number", "end_date")
        before = list(watches)
        with patch("app.providers.services.get_media_metadata", side_effect=OSError) as provider:
            self.page.goto(f"{self.live_server_url}/", wait_until="domcontentloaded")
            card = self.page.locator("#media-grid-season > div")
            actions = card.get_by_role("button", name="Actions for Show 101 S1")
            expect(actions).to_have_attribute("aria-expanded", "false")
            card.locator("[data-media-poster-link]").hover()
            expect(actions).to_have_css("opacity", "1")
            actions.click()
            card.get_by_role("button", name="Edit tracking", exact=True).click()
            status = self.page.get_by_label("Status", exact=True)
            save = self.page.get_by_role("button", name="Update", exact=True)
            more = self.page.get_by_text("More options", exact=True)
            poster = self.page.get_by_label("Season poster URL")
            delete = self.page.get_by_role("button", name="Delete", exact=True)
            hint = self.page.get_by_text("Your watch history is kept.")
            expect(save).to_be_visible()
            expect(poster).to_be_hidden()
            expect(delete).to_be_hidden()
            expect(hint).to_be_hidden()
            status.select_option(Status.COMPLETED.value)
            expect(hint).to_be_visible()
            more.click()
            expect(poster).to_be_visible()
            expect(delete).to_be_visible()
            more.click()
            save.click()
            expect(card).to_have_count(0)
        provider.assert_not_called()

        season.refresh_from_db()
        self.assertEqual(season.status, Status.COMPLETED.value)
        self.assertEqual(list(watches.all()), before)

        metadata = self._season_metadata(season, 12)
        details = reverse("season_details", args=[Sources.TMDB.value, "101", "show-101", 1])
        with (
            patch("app.providers.services.get_media_metadata", return_value=metadata),
            patch("app.providers.tmdb.fetch_season_multilingual", return_value={}),
        ):
            self.page.goto(f"{self.live_server_url}{details}?filter=unwatched", wait_until="domcontentloaded")
            expect(self.page.get_by_role("heading", level=2, name="Episode 3", exact=True)).to_be_visible()
            expect(self.page.get_by_role("heading", level=2, name="Episode 12", exact=True)).to_be_visible()
            expect(self.page.get_by_role("heading", level=2, name="Episode 1", exact=True)).to_have_count(0)

    @staticmethod
    def _season_metadata(season, episode_count):
        return {
            "title": season.item.title,
            "season/1": {
                "title": season.item.title,
                "media_id": season.item.media_id,
                "media_type": "season",
                "source": Sources.TMDB.value,
                "season_number": 1,
                "season_title": "Season 1",
                "episodes": [
                    {
                        "episode_number": number, "name": f"Episode {number}",
                        "air_date": "2020-01-01", "still_path": None,
                        "overview": "", "runtime": 30,
                    }
                    for number in range(1, episode_count + 1)
                ],
            },
        }

    def test_skip_episode_is_reversible_and_home_watches_the_next_available_episode(self):
        season = _create_home_season(
            self.user, "101", [1, 2, 3], watched=(1,), source=Sources.TMDB.value,
        )
        metadata = self._season_metadata(season, 3)
        Event.objects.bulk_create([
            Event(item=season.item, content_number=number, datetime=timezone.now())
            for number in (1, 2, 3)
        ])
        details = reverse("season_details", args=[Sources.TMDB.value, "101", "show-101", 1])
        with (
            patch("app.providers.services.get_media_metadata", return_value=metadata),
            patch("app.providers.tmdb.fetch_season_multilingual", return_value={}),
            patch("app.providers.tmdb.tv_with_seasons", return_value=metadata),
        ):
            page = self.page
            page.goto(f"{self.live_server_url}{details}?filter=unwatched")
            episode = page.locator("#season-episode-2")
            track = episode.get_by_role("button", name="Track episode 2", exact=True)
            track.click()
            page.get_by_role("button", name="Skip episode", exact=True).click()
            expect(episode).to_have_count(0)
            self.assertEqual(season.episodes.count(), 1)

            page.get_by_role("link", name="Skipped", exact=True).click()
            expect(episode).to_be_visible()
            track.click()
            page.get_by_role("button", name="Restore to unwatched").click()
            expect(episode).to_have_count(0)

            page.get_by_role("link", name="Unwatched", exact=True).click()
            expect(episode).to_be_visible()
            track.click()
            page.get_by_role("button", name="Skip episode", exact=True).click()
            expect(episode).to_have_count(0)
            page.goto(f"{self.live_server_url}/")
            section = page.locator("#home-section-season")
            expect(section.get_by_text("1 / 2", exact=True)).to_be_visible()
            section.get_by_role("button", name="Watch next episode").click()
            expect(section.get_by_text("Mark this season as completed?")).to_be_visible()
            section.get_by_role("button", name="Yes", exact=True).click()
            expect(section).to_have_count(0)

        season.refresh_from_db()
        self.assertEqual(season.status, Status.COMPLETED.value)
        self.assertEqual(season.skipped_episode_numbers, {2})
        self.assertEqual(set(season.episodes.values_list("item__episode_number", flat=True)), {1, 3})

    @override_settings(TRACK_TIME=True)
    def test_mark_episode_watched_from_season_details(self):
        season = _create_home_season(
            self.user, "101", [1, 2, 3], watched=(1,), source=Sources.TMDB.value,
        )
        metadata = self._season_metadata(season, 3)

        def get_metadata(media_type, *args):
            return metadata["season/1"] if media_type == "season" else metadata

        details = reverse("season_details", args=[Sources.TMDB.value, "101", "show-101", 1])
        with (
            patch("app.providers.services.get_media_metadata", side_effect=get_metadata),
            patch("app.providers.tmdb.fetch_season_multilingual", return_value={}),
            patch("app.providers.tmdb.tv_with_seasons", return_value=metadata),
        ):
            url = f"{self.live_server_url}{details}?filter=unwatched&sort=desc"
            self.page.goto(url, wait_until="domcontentloaded")
            navigation = self.page.evaluate("performance.timeOrigin")
            self.page.evaluate("window.nextEpisodeCard = document.getElementById('season-episode-3')")
            tracker = self.page.locator(".media-overview-heading #season-tracker-control")
            progress = tracker.locator("[data-tracking-progress]")
            expect(tracker.get_by_role("button", name="Edit tracking")).to_be_visible()
            expect(progress).to_have_text("1 / 3 watched")
            watch = self.page.get_by_role("button", name="Track episode 2", exact=True)
            watch.click()
            date = self.page.locator("#season-episode-2 input[name=end_date]")
            expect(date).to_have_attribute("type", "datetime-local")
            date.fill("2024-01-02T14:30")
            self.page.get_by_role("button", name="Add watch", exact=True).click()
            expect(watch).to_have_count(0)
            tracked = season.episodes.get(item__episode_number=2)
            self.assertEqual(timezone.localtime(tracked.end_date).strftime("%Y-%m-%dT%H:%M"), "2024-01-02T14:30")
            expect(progress).to_have_text("2 / 3 watched")
            self.assertTrue(self.page.evaluate(
                "window.nextEpisodeCard === document.getElementById('season-episode-3')",
            ))

            watch_last = self.page.get_by_role("button", name="Track episode 3", exact=True)
            watch_last.click()
            self.page.get_by_role("button", name="Add watch", exact=True).click()
            expect(self.page.get_by_role("heading", name="Complete Season?")).to_be_visible()
            self.assertFalse(season.episodes.filter(item__episode_number=3).exists())
            self.page.get_by_role("button", name="No, keep as In Progress").click()
            expect(watch_last).to_have_count(0)
            self.assertTrue(season.episodes.filter(item__episode_number=3).exists())
            expect(self.page).to_have_url(url)
            self.assertEqual(self.page.evaluate("performance.timeOrigin"), navigation)

        season.refresh_from_db()
        self.assertEqual(season.status, Status.IN_PROGRESS.value)

    def test_season_watch_refresh_preserves_scroll_and_retry_does_not_record_again(self):
        season = _create_home_season(
            self.user, "101", range(1, 10), watched=(1,), source=Sources.TMDB.value,
        )
        metadata = self._season_metadata(season, 9)

        def get_metadata(media_type, *args):
            return metadata["season/1"] if media_type == "season" else metadata

        def fail_refresh_once(route):
            if route.request.headers.get("x-season-fragment") == "1":
                route.fulfill(status=503, body="Temporarily unavailable")
            else:
                route.continue_()

        details = reverse("season_details", args=[Sources.TMDB.value, "101", "show-101", 1])
        with (
            patch("app.providers.services.get_media_metadata", side_effect=get_metadata),
            patch("app.providers.tmdb.fetch_season_multilingual", return_value={}),
            patch("app.providers.tmdb.tv_with_seasons", return_value=metadata),
        ):
            self.page.goto(
                f"{self.live_server_url}{details}?filter=unwatched&sort=desc",
                wait_until="domcontentloaded",
            )
            navigation = self.page.evaluate("performance.timeOrigin")
            self.page.route(
                lambda url: url.startswith(f"{self.live_server_url}{details}?"),
                fail_refresh_once,
                times=1,
            )
            watch = self.page.get_by_role("button", name="Track episode 6", exact=True)
            watch.click()
            self.page.get_by_role("button", name="Add watch", exact=True).click()
            expect(self.page.get_by_text("Changes saved. The episode list could not refresh.")).to_be_visible()
            self.assertEqual(season.episodes.filter(item__episode_number=6).count(), 1)
            self.page.evaluate("""() => {
              const card = document.getElementById('season-episode-6');
              window.scrollBy(0, card.getBoundingClientRect().top - 160);
              window.watchCardTop = card.getBoundingClientRect().top;
              document.querySelector('#season-watch-refresh button').click();
            }""")
            expect(watch).to_have_count(0)
            expect(self.page.locator("#season-watch-refresh")).to_be_hidden()
            self.page.wait_for_function(
                """Math.abs(document.getElementById('season-episode-5').getBoundingClientRect().top
                   - window.watchCardTop) < 2""",
            )
            self.assertEqual(season.episodes.filter(item__episode_number=6).count(), 1)
            self.assertEqual(self.page.evaluate("performance.timeOrigin"), navigation)

    def test_tv_manual(self):
        """Test the manual creation of a TV show."""
        # Create TV show
        self.page.get_by_role("link", name="Create Custom").click()
        self.page.get_by_role("button", name="TV Show", exact=True).click()
        self.page.get_by_placeholder("Enter title").click()
        self.page.get_by_placeholder("Enter title").fill("Friends")
        self.page.get_by_placeholder("Enter image URL").click()
        self.page.get_by_placeholder("Enter image URL").fill(
            "https://media.themoviedb.org/t/p/w300_and_h450_bestv2/2koX1xLkpTQM4IZebYvKysFW1Nh.jpg",
        )
        self.page.locator("main select[name=status]").select_option(Status.IN_PROGRESS.value)
        self.page.get_by_role("button", name="Create Entry").click()
        expect(self.page.locator("#notifications")).to_contain_text(
            "Friends added successfully.",
        )

        # Create season
        self.page.get_by_role("button", name="Season").click()
        expect(self.page.get_by_role("main")).to_contain_text("Parent TV Show")
        self.page.get_by_placeholder("Search for a TV show...").click()
        self.page.get_by_placeholder("Search for a TV show...").type("fri")
        expect(self.page.locator("#parent-tv-results")).to_contain_text("Friends")
        self.page.get_by_role("button", name="Friends").click()
        self.page.get_by_placeholder("Enter image URL").click()
        self.page.get_by_placeholder("Enter image URL").fill(
            "https://media.themoviedb.org/t/p/w130_and_h195_bestv2/odCW88Cq5hAF0ZFVOkeJmeQv1nV.jpg",
        )
        self.page.get_by_role("button", name="Create Entry").click()
        expect(self.page.locator("body")).to_contain_text(
            "Friends S1 added successfully.",
        )

        # Create episode
        self.page.get_by_role("button", name="Episode").click()
        expect(self.page.get_by_role("main")).to_contain_text("Parent Season")
        self.page.get_by_placeholder("Search for a season...").click()
        self.page.get_by_placeholder("Search for a season...").type("frien")
        expect(self.page.locator("#parent-season-results")).to_contain_text(
            "Friends - Season 1",
        )
        self.page.get_by_role("button", name="Friends - Season").click()
        self.page.get_by_placeholder("Enter image URL").click()
        self.page.get_by_placeholder("Enter image URL").fill(
            "https://media.themoviedb.org/t/p/w227_and_h127_bestv2/v6Elr1W2elOyGi1MClgV0mIBVHC.jpg",
        )
        self.page.get_by_placeholder("Enter title").fill("Pilot")
        self.page.get_by_role("button", name="Create Entry").click()
        expect(self.page.locator("body")).to_contain_text(
            "Pilot S1E1 added successfully.",
        )

        # Check visibility
        self.page.get_by_role("link", name="TV Shows").click()
        self.page.get_by_role("link", name="Grid View").click()
        expect(self.page.get_by_role("main")).to_contain_text("Friends")
        self.page.get_by_role("link", name="TV Seasons").click()
        self.page.get_by_role("link", name="Grid View").click()
        expect(self.page.get_by_role("main")).to_contain_text("Friends S1")
        self.page.get_by_role("link", name="TV Shows").click()
        self.page.locator("main a[title=Friends]").click()
        expect(self.page.get_by_role("main")).to_contain_text("Friends")
        expect(self.page.get_by_role("main")).to_contain_text("Season 1")
        self.page.locator('main a[title="Season 1"]').click()
        expect(self.page.get_by_role("main")).to_contain_text("Season 1")
        expect(self.page.get_by_role("main")).to_contain_text(
            "Episode 1 • Unknown air date",
        )
