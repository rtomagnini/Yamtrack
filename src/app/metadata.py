"""Resolve personal metadata without changing catalog data or provider caches."""

from copy import copy, deepcopy

from django.conf import settings
from django.db.models import F, OuterRef, Subquery
from django.db.models.functions import Coalesce

from app.models import TV, ItemMetadataOverride, MediaTypes, Sources


def runtime_expression(user):
    """SQL runtime for a Movie/Episode queryset, including personal corrections."""
    if user is None:
        return F("item__runtime")
    corrections = ItemMetadataOverride.objects.filter(user=user, item_id=OuterRef("item_id"))
    return Coalesce(Subquery(corrections.values("runtime")[:1]), F("item__runtime"))


def user_overrides(user):
    """Load corrections once per request's user object, shared by cards and views."""
    if not user or not user.is_authenticated:
        return {}
    if not hasattr(user, "_item_metadata_overrides"):
        user._item_metadata_overrides = {
            (row.item.source, row.item.media_type, row.item.media_id,
             row.item.season_number, row.item.episode_number): row
            for row in ItemMetadataOverride.objects.filter(user=user).select_related("item")
        }
    return user._item_metadata_overrides


def _field(item, name):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def override_for(item, user):
    def number(name):
        raw = _field(item, name)
        return int(raw) if raw not in (None, "") else None

    key = (_field(item, "source"), _field(item, "media_type"), str(_field(item, "media_id")),
           number("season_number"), number("episode_number"))
    return user_overrides(user).get(key)


def save_artwork_overrides(item, user, form):
    """Keep omitted artwork and unrelated personal corrections intact."""
    changes = {
        field: form.cleaned_data[key] or None
        for key, field in (("poster_url", "image"), ("backdrop_url", "backdrop_url"))
        if key in form.cleaned_data and key in form.data
    }
    if not changes:
        return
    overrides = ItemMetadataOverride.objects.filter(user=user, item=item)
    if any(changes.values()):
        overrides.update_or_create(user=user, item=item, defaults=changes)
    else:
        overrides.update(**changes)
        overrides.filter(title=None, runtime=None, image=None, backdrop_url=None, air_date=None).delete()
    if hasattr(user, "_item_metadata_overrides"):
        del user._item_metadata_overrides


def default_poster(item, user, series_image=None):
    """Resolve the poster shown when the item has no personal artwork."""
    image = _field(item, "image")
    if image and image != settings.IMG_NONE:
        return image
    source = _field(item, "source")
    if _field(item, "media_type") != MediaTypes.SEASON or source == Sources.YOUTUBE:
        return image
    media_id = str(_field(item, "media_id"))
    series = override_for({"source": source, "media_type": MediaTypes.TV, "media_id": media_id}, user)
    if series and series.image:
        return series.image
    if series_image and series_image != settings.IMG_NONE:
        return series_image
    if not user or not user.is_authenticated:
        return settings.IMG_NONE
    # Home and library cards have no provider response. Load poster URLs once per request.
    if not hasattr(user, "_series_posters"):
        shows = TV.objects.filter(user=user, item__media_type=MediaTypes.TV).order_by()
        user._series_posters = {
            (provider, key): poster
            for provider, key, poster in shows.values_list(
                "item__source", "item__media_id", "item__image",
            )
        }
    return user._series_posters.get((source, media_id)) or settings.IMG_NONE


def display_metadata(item, user, *, series_image=None):
    """Return a copy with corrected fields; never mutate a shared provider result."""
    correction = override_for(item, user)
    image = _field(item, "image")
    poster = (correction and correction.image) or default_poster(item, user, series_image)
    if correction is None and image == poster:
        return item
    result = deepcopy(item) if isinstance(item, dict) else copy(item)
    for field in ("title", "image", "runtime", "backdrop_url", "air_date"):
        value = poster if field == "image" else getattr(correction, field, None)
        if value is not None:
            if isinstance(result, dict):
                result[field] = value.isoformat() if field == "air_date" else value
            else:
                setattr(result, field, value)
    if isinstance(result, dict) and correction and correction.runtime is not None and "details" in result:
        result["details"]["runtime"] = f"{correction.runtime} min"
    return result
