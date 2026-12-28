from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from users.models import ProfilePhoto

pytestmark = pytest.mark.django_db


def upload(fmt="PNG"):
    data = BytesIO()
    image = Image.new("RGB", (400, 300), "purple")
    exif = Image.Exif()
    exif[270] = "Private caption"
    image.save(data, fmt, exif=exif)
    return SimpleUploadedFile(f"photo.{fmt.lower()}", data.getvalue())


def test_photo_lifecycle(client, django_user_model):
    owner = django_user_model.objects.create_user(username="photo")
    other = django_user_model.objects.create_user(username="other")
    url = reverse("account")
    client.force_login(owner)
    assert b"Choose photo" in client.get(url).content
    previous = None
    for fmt in ("PNG", "JPEG", "WEBP"):
        assert client.post(url, {"photo_action": "save", "photo": upload(fmt)}).status_code == 302
        photo = ProfilePhoto.objects.get(user=owner)
        current = reverse("profile_photo", args=[photo.version])
        assert current.encode() in client.get(url).content
        if previous:
            assert client.get(previous).status_code == 404
        response = client.get(current)
        assert response["Content-Type"] == "image/jpeg"
        assert "private" in response["Cache-Control"]
        with Image.open(BytesIO(response.content)) as saved:
            assert saved.size == (256, 256)
            assert not saved.getexif()
        previous = current

    client.force_login(other)
    assert client.get(current).status_code == 404
    client.post(url, {"photo_action": "remove"})
    client.force_login(owner)
    assert client.get(current).status_code == 200
    client.post(url, {"photo_action": "remove"})
    assert client.get(current).status_code == 404
    assert b"Choose photo" in client.get(url).content


def test_bad_upload_preserves_photo_and_demo_cannot_edit(client, django_user_model):
    user = django_user_model.objects.create_user(username="invalid")
    client.force_login(user)
    url = reverse("account")
    client.post(url, {"photo_action": "save", "photo": upload()})
    original = ProfilePhoto.objects.get(user=user).version
    for contents in (b"<svg/>", b"x" * (10 * 1024 * 1024 + 1)):
        response = client.post(url, {
            "photo_action": "save", "photo": SimpleUploadedFile("fake.png", contents),
        })
        assert response.context["photo_form"].errors["photo"]
    user.is_demo = True
    user.save(update_fields=["is_demo"])
    client.post(url, {"photo_action": "save", "photo": upload()})
    client.post(url, {"photo_action": "remove"})
    assert ProfilePhoto.objects.get(user=user).version == original
