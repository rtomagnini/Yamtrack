"""Local header search. Never fetch provider metadata while typing."""

from django.apps import apps
from django.db.models import Case, Count, F, FilteredRelation, Q, When
from django.db.models.functions import Coalesce, Lower

from app.helpers import minutes_to_hhmm
from app.models import TV, Episode, Item, MediaTypes, Sources
from app.templatetags.app_tags import long_unit, media_status_readable, media_url


def _tracking(user, kinds):
    for kind in sorted(kinds):
        model = TV if kind == "youtube" else apps.get_model("app", kind)
        rows = model.objects.filter(user=user, item__media_type=kind).order_by()
        if kind == "season":
            rows = rows.exclude(item__source=Sources.YOUTUBE)
        yield kind, rows


def _progress(user, kinds, items):
    """Read only the displayed titles, including the newest tracking for repeats."""
    ids = [item.pk for item in items]
    queries = []
    for kind, rows in _tracking(user, kinds):
        rows = rows.filter(item_id__in=ids)
        if kind in {"tv", "youtube", "season"}:
            path = "episodes" if kind == "season" else "seasons__episodes"
            if kind == "youtube":
                condition = Q(seasons__episodes__end_date__isnull=False)
            elif kind == "tv":
                condition = ~Q(seasons__item__season_number=0)
            else:
                condition = None
            amount = Count(path + "__item_id", distinct=True, filter=condition)
        else:
            amount = F("progress")
        queries.append(rows.values("item_id", "status", "id").annotate(amount=amount))
    progress = {}
    if queries:
        for row in queries[0].union(*queries[1:], all=True).order_by("-id"):
            progress.setdefault(row["item_id"], row)
    return progress


def _summary(kind, row):
    amount = row["amount"]
    if not amount or kind == "movie":
        return media_status_readable(row["status"])
    if kind == "book":
        return f"{amount}%"
    if kind == "game":
        return minutes_to_hhmm(amount)
    unit = "Episode" if kind == "tv" else long_unit(kind)
    return f"{amount} {unit.lower()}{'' if amount == 1 else 's'}"


def suggestions(user, term, kind):
    """Rank titles across visible categories, keeping search private to this user."""
    kinds = set(user.get_enabled_media_types() if user.hide_from_search else MediaTypes.values)
    kinds -= {"episode", "youtube_video"}
    if kind != "all":
        kinds &= {kind}
    if not kinds:
        return []

    tracked = [rows.values("item_id") for _, rows in _tracking(user, kinds)]
    scope = Q(pk__in=tracked[0].union(*tracked[1:], all=True))
    if "youtube" in kinds:
        channels = TV.objects.filter(user=user, item__media_type="youtube").values("item__media_id")
        scope |= Q(source=Sources.YOUTUBE, media_type="episode", media_id__in=channels)

    matches = (
        Item.objects.filter(scope)
        .annotate(personal=FilteredRelation("metadata_overrides", condition=Q(metadata_overrides__user=user)))
        .annotate(name=Coalesce("personal__title", "title"), poster=Coalesce("personal__image", "image"))
        .filter(Q(name__icontains=term) | Q(title__icontains=term))
        .annotate(
            rank=Case(When(name__iexact=term, then=0), When(name__istartswith=term, then=1), default=2),
            secondary=Case(When(media_type="episode", then=2), When(media_type="season", then=1), default=0),
        )
        .order_by("rank", "secondary", Lower("name"), "-season_number", "-air_date", "pk")
    )
    items = list(matches[:7])
    visible = {item.media_type for item in items}
    progress = _progress(user, kinds & visible, items)
    watched = set()
    if "episode" in visible:
        watched = set(Episode.objects.filter(
            related_season__user=user, item_id__in=[i.pk for i in items], end_date__isnull=False,
        ).values_list("item_id", flat=True))

    results = []
    for item in items:
        item.title = item.name
        video = item.media_type == "episode"
        if video:
            summary = "Watched" if item.pk in watched else "Unwatched"
        elif item.pk in progress:
            summary = _summary(item.media_type, progress[item.pk])
        else:
            continue
        results.append({
            "title": item.title if video else str(item),
            "image": item.poster,
            "url": media_url(item),
            "type": "youtube_video" if video else item.media_type,
            "category": "YouTube Video" if video else item.get_media_type_display(),
            "progress": summary,
        })
    return results
