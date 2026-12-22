"""Resolve linked manual and TMDB shows within one user's library."""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar

from django.db.models import Case, Exists, F, OuterRef, Value, When

from app.models import TV, Episode, Item, Season, Sources, Status

BLOCKED = {Status.DROPPED, Status.PAUSED}


def priority(show):
    return (
        show.status in BLOCKED,
        show.status != Status.IN_PROGRESS,
        show.item.source != Sources.MANUAL,
        show.pk,
    )


def manual_shows(user):
    """Use a season reference only when the parent has no ID and seasons agree."""
    shows = list(
        TV.objects.filter(user=user, item__source=Sources.MANUAL)
        .select_related("item")
        .order_by()
    )
    missing = [show.pk for show in shows if not show.item.tmdb_id]
    references = defaultdict(set)
    if missing:
        for pk, ref in (
            Season.objects.filter(
                user=user,
                related_tv_id__in=missing,
                item__source=Sources.MANUAL,
            )
            .order_by()
            .values_list("related_tv_id", "item__tmdb_id")
        ):
            if ref:
                references[pk].add(ref)
    for show in shows:
        ids = references[show.pk]
        ref = show.item.tmdb_id or (next(iter(ids)) if len(ids) == 1 else None)
        if ref:
            yield ref, show


def tracked_shows(user, refs):
    return (
        TV.objects.filter(
            user=user,
            item__source=Sources.TMDB,
            item__media_id__in=refs,
        )
        .select_related("item")
        .order_by()
    )


# Keep mappings local to one dashboard request or annual recap generation.
_reports = ContextVar("series_reports", default=None)


@contextmanager
def report_scope():
    token = _reports.set({})
    try:
        yield
    finally:
        _reports.reset(token)


def series_report(user):
    cache = _reports.get()
    if cache is None:
        return SeriesReport(user)
    if user.pk not in cache:
        cache[user.pk] = SeriesReport(user)
    return cache[user.pk]


class SeriesReport:
    def __init__(self, user):
        self.user = user
        groups = defaultdict(list)
        for ref, show in manual_shows(user):
            groups[ref].append(show)
        for show in tracked_shows(user, list(groups)):
            groups[show.item.media_id].append(show)

        self.aliases = {}
        self.groups = []
        for shows in groups.values():
            if len(shows) < 2:
                continue
            ordered = sorted(shows, key=priority)
            self.groups.append(ordered)
            for show in ordered[1:]:
                self.aliases[show.pk] = ordered[0]

    def title(self, field):
        parent = "related_season__related_tv"
        default = F(f"{parent}__{field}")
        if not self.aliases:
            return default
        return Case(
            *[
                When(
                    related_season__related_tv_id=pk,
                    then=Value(
                        show.item.title
                        if field == "item__title"
                        else getattr(show, field)
                    ),
                )
                for pk, show in self.aliases.items()
            ],
            default=default,
            output_field=(
                Item._meta.get_field("title") if field == "item__title" else TV._meta.pk
            ),
        )

    def watches(self):
        user = self.user
        rows = Episode.objects.filter(related_season__user=user, end_date__isnull=False)
        # Only identical timestamps across linked records are duplicates.
        for group in self.groups:
            preferred = []
            for show in group:
                if preferred:
                    same_watch = Episode.objects.filter(
                        related_season__user=user,
                        related_season__related_tv_id__in=preferred,
                        related_season__item__season_number=OuterRef(
                            "related_season__item__season_number"
                        ),
                        item__episode_number=OuterRef("item__episode_number"),
                        end_date=OuterRef("end_date"),
                    )
                    # Restrict the correlated lookup to the secondary tracker.
                    copies = Episode.objects.filter(
                        Exists(same_watch), related_season__related_tv_id=show.pk,
                    ).order_by()
                    rows = rows.exclude(pk__in=copies.values("pk"))
                preferred.append(show.pk)
        return rows
