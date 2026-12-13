import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import expect, sync_playwright

from app.models import Item


class IntegrationTest(StaticLiveServerTestCase):
    """Integration tests for the application."""

    @classmethod
    def setUpClass(cls):
        """Set up the test class."""
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        # use headless=False, slow_mo=400 to see the browser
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

    def open_lists_for_title(self):
        title = {
            "media_type": "anime", "media_id": "437", "source": "mal",
            "title": "Perfect Blue", "image": "/static/cover.jpg",
        }
        Item.objects.create(**title)
        self.page.get_by_label("Media type", exact=True).select_option("anime")
        field = self.page.get_by_role("searchbox", name="Search query")
        field.fill("perfect blue")
        with patch("app.providers.services.search", return_value={"results": [title]}):
            field.press("Enter")
            card = self.page.locator(".search-results .media-action-card")
            card.hover()
        card.get_by_role("button", name="Actions for Perfect Blue").click()
        card.get_by_role("button", name="Lists", exact=True).click()
        return card.locator("[data-modal-content]:visible")

    def test_blank_modal(self):
        """Test the blank modal for creating a list."""
        modal = self.open_lists_for_title()
        expect(modal).to_contain_text("You haven't created any lists yet.")
        modal.get_by_role("link", name="Create a list").click()
        expect(self.page.locator("#id_name")).to_be_visible()

    def test_flow(self):
        """Test the flow of adding an item to a list and editing the list."""
        # Create list
        self.page.get_by_role("link", name="Lists").click()
        self.page.locator("#lists-grid").get_by_role("button", name="New List").click()
        expect(self.page.get_by_role("heading", name="Create New List")).to_be_visible()
        self.page.locator("#id_name").click()
        self.page.locator("#id_name").fill("test")
        self.page.get_by_role("button", name="Create List").click()
        expect(
            self.page.locator("#lists-grid div").filter(has_text="T 0 items").nth(1),
        ).to_be_visible()

        # Add item to list
        modal = self.open_lists_for_title()
        expect(modal).to_contain_text("test")
        modal.get_by_role("button", name="Add", exact=True).click()
        expect(modal).to_contain_text("Remove")
        modal.get_by_role("button").first.click()

        # Edit list
        self.page.get_by_role("link", name="Lists").click()
        expect(
            self.page.locator("#lists-grid div").filter(has_text="T 1 item").nth(1),
        ).to_be_visible()
        self.page.get_by_role("button", name="Edit list").click()
        expect(self.page.locator("#lists-grid")).to_contain_text("Edit List")
        self.page.locator("#lists-grid input[name$=name]:visible").fill("test rename")
        self.page.get_by_role("button", name="Save").click()
