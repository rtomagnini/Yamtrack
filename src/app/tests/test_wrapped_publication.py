from datetime import date
from io import BytesIO
from unittest.mock import patch

import pytest
from django.urls import reverse
from PIL import Image

from app.models import AnnualWrapped, WrappedGeneration
from app.providers.youtube import video_categories
from app.tasks import enqueue_wrapped, generate_annual_wrapped
from app.wrapped_artwork import archive, local_artwork

pytestmark = pytest.mark.django_db


def test_failure_retry_and_duplicate_delivery(client, django_user_model, django_capture_on_commit_callbacks):
    user = django_user_model.objects.create_user(username="listener")
    client.force_login(user)
    url = reverse("wrapped_status", args=[2024])
    with patch("app.tasks.generate_wrapped", side_effect=ValueError("private URL")):
        with pytest.raises(ValueError):
            generate_annual_wrapped(user.pk, 2024)
    job = WrappedGeneration.objects.get(user=user, year=2024)
    assert job.error == "ValueError"
    assert client.get(url).json() == {"ready": False, "failed": True}
    with patch("app.tasks.generate_annual_wrapped.delay") as send:
        assert enqueue_wrapped(user.pk, 2024)
        assert not enqueue_wrapped(user.pk, 2024)
        send.assert_called_once_with(user.pk, 2024)
    with patch("app.tasks.archive_wrapped_artwork.delay") as save:
        with django_capture_on_commit_callbacks(execute=True):
            generate_annual_wrapped(user.pk, 2024)
        save.assert_called_once_with(AnnualWrapped.objects.get(user=user).pk)
    job.refresh_from_db()
    assert job.state == WrappedGeneration.State.READY
    assert not job.error
    assert client.get(url).json() == {"ready": True, "failed": False}
    with patch("app.tasks.generate_wrapped") as generate:
        assert not enqueue_wrapped(user.pk, 2024)
        generate_annual_wrapped(user.pk, 2024)
        generate.assert_not_called()


def test_artwork_is_private_and_preserves_snapshot(client, django_user_model):
    owner = django_user_model.objects.create_user(username="owner")
    source = "https://i.scdn.co/image/example"
    data = {"image": source, "cover": source, "background": "https://localhost/photo"}
    recap = AnnualWrapped.objects.create(
        user=owner, year=2024, period_end=date(2024, 12, 31), data=data,
    )
    buf = BytesIO()
    Image.new("RGB", (1920, 960)).save(buf, "PNG")
    with patch("app.wrapped_artwork.requests.get") as get:
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.iter_content.return_value = [b"invalid"]
        archive(recap)
        assert local_artwork(recap) == data
        response.iter_content.return_value = [buf.getvalue()]
        archive(recap)
        archive(recap)
        assert get.call_count == 2
        get.assert_called_with(source, stream=True, timeout=4, allow_redirects=False)
    url = local_artwork(recap)["image"]
    assert url == reverse("wrapped_artwork", args=[2024, recap.artwork.get().pk])
    assert recap.data["image"] == source
    client.force_login(owner)
    result = client.get(url)
    assert result["Content-Type"] == "image/jpeg"
    assert Image.open(BytesIO(result.content)).size == (960, 480)
    client.force_login(django_user_model.objects.create_user(username="other"))
    assert client.get(url).status_code == 404
    assert not client.get(reverse("wrapped_status", args=[2024])).json()["ready"]


def test_cached_categories_without_api_key(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                   "LOCATION": "wrapped-publication"}}
    settings.YOUTUBE_API_KEY = "test"
    ids = [f"video{i}" for i in range(51)]
    with patch("app.providers.youtube._category_items") as fetch:
        fetch.side_effect = [
            [{"id": ids[0], "snippet": {"categoryId": "10"}}], [],
            [{"id": "10", "snippet": {"title": "Music"}}],
        ]
        expected = {ids[0]: "Music"}
        assert video_categories(ids) == expected
        assert video_categories(ids) == expected
        settings.YOUTUBE_API_KEY = ""
        assert video_categories(ids) == expected
        assert fetch.call_count == 3
