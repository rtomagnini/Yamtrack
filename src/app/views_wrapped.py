from calendar import month_name
from datetime import date, datetime, time

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from app import music
from app.helpers import minutes_to_hhmm
from app.models import AnnualWrapped, WrappedArtwork, WrappedGeneration
from app.wrapped_artwork import local_artwork
from app.wrapped import featured_year, publication_date, recap_version, youtube_categories_by_time


FORMATS = {
    "tv": ("TV Shows", "#ae9bff"),
    "movie": ("Movies", "#ffcf70"),
    "youtube": ("YouTube", "#ff808c"),
    "game": ("Games", "#71cbff"),
    "book": ("Reading", "#ff9ee2"),
    "music": ("Music", "#62efbd"),
}


def _opening_title(data):
    """Use the profile stored with this edition, including older habit profiles."""
    titles = {
        "Night Owl": "after dark",
        "Early Bird": "in mornings",
        "Weekend Warrior": "in weekends",
        "Daily Ritual": "day by day",
        "Afternoon Regular": "in afternoons",
        "Evening Regular": "in evenings",
        "Binge Watcher": "in episodes",
        "Binge Master": "in episodes",
        "Soundtrack": "in music",
        "Loyal Fan": "on repeat",
        "Channel Surfer": "on YouTube",
        "Completionist": "in finales",
        "Explorer": "in discovery",
        "All-Rounder": "in the mix",
    }
    for key in ("personality", "habits"):
        profile = ((data.get(key) or {}).get("name") or "").removeprefix("The ")
        if profile in titles:
            return titles[profile]
    return "in media"


def _closing_line(data):
    """Use only the edition's saved facts, including older habit profiles."""
    habits = data.get("habits") or {}
    profile = ((data.get("personality") or habits).get("name") or "").removeprefix("The ")
    if profile in {"Night Owl", "Early Bird", "Evening Regular", "Afternoon Regular"} and habits.get("peak_hour"):
        return f"Your year had a rhythm of its own. Your busiest hour started at {habits['peak_hour']}."
    runs = (data.get("series") or {}).get("marathons") or []
    if profile in {"Binge Master", "Binge Watcher"} and runs:
        return f"One more episode turned into {runs[0]['count']} in a row with {runs[0]['title']}."
    artists = (data.get("music") or {}).get("rankings", {}).get("ms", {}).get("Artists", [])
    if profile == "Soundtrack" and artists:
        return f"If your year had a soundtrack, {artists[0]['name']} would open it."
    if profile == "Channel Surfer":
        channel = next((f for f in data.get("favorites", []) if f.get("label") == "Most-watched channel"), None)
        if channel:
            return f"You kept coming back to {channel['title']}. Which channel will be next?"
    if profile == "Completionist":
        return "You saw most of your stories through to the end. Time to pick a new beginning."
    if profile == "Explorer":
        return "You made a habit of trying something new. What will you discover next?"
    streak = data.get("longest_streak", 0)
    if streak >= 3:
        return f"For {streak:,} days in a row, you made time for your favorites."
    if data.get("peak_month"):
        return f"{data['peak_month']} was your busiest month. What will top it next year?"
    days = data.get("active_days", 0)
    if days > 1:
        return f"You made room for your favorites on {days:,} different days."
    return "Every favorite starts with a first time. What will yours be?"


def _card_favorites(data):
    """Prioritize one highlight per format, keeping the card free of private fields."""
    choices = []
    kinds = {"Most-watched show": "tv", "Most-watched channel": "youtube", "Most-played game": "game"}

    def add(kind, label, title, image, value):
        if title and not any(
            row["title"] == title and (row["kind"] == kind or "rating" in (row["kind"], kind))
            for row in choices
        ):
            choices.append({
                "kind": kind, "color": FORMATS.get(kind, ("", "#ffcf70"))[1],
                "label": label, "title": title, "image": image or "", "value": value,
            })

    favorites = data.get("favorites", [])
    for row in favorites:
        if row["label"] in kinds:
            add(kinds[row["label"]], row["label"], row["title"], row.get("image"), row.get("value", ""))

    rankings = (data.get("music") or {}).get("rankings", {}).get("ms", {})
    artists = rankings.get("Artists") or []
    if artists:
        artist = artists[0]
        add("music", "Top artist", artist["name"], artist.get("cover"), artist.get("time", ""))
    films = (data.get("cinema") or {}).get("rated", [])
    if films:
        film = films[0]
        add("movie", "Top movie", film["title"], film.get("image"), f"{film['score']} / 10")

    def add_ranked(kind, label, row):
        add(kind, label, row["title"], row.get("image"), row.get("time") or f"{row.get('count', 0)} logged")

    groups = []
    for group in data.get("counts", []):
        kind, label = {
            "Movies watched": ("movie", "Movie"),
            "Episodes watched": ("tv", "TV show"),
            "Play sessions": ("game", "Game"),
            "YouTube videos watched": ("youtube", "Channel"),
            "Comic issues read": ("book", "Comic"),
            "Manga chapters read": ("book", "Manga"),
        }.get(group["label"], ("book", "Book"))
        rows = group.get("top", [])
        if kind == "youtube":
            rows = (data.get("channels") or {}).get("by_views", [])
        groups.append((kind, label, rows))
        if rows and not any(choice["kind"] == kind for choice in choices):
            add_ranked(kind, label, rows[0])
    for row in favorites:
        if row["label"] not in kinds:
            add("rating", row["label"], row["title"], row.get("image"), row.get("value", ""))
    for key, label in (("Tracks", "Top track"), ("Albums", "Top album")):
        if ranks := rankings.get(key):
            entry = ranks[0]
            add("music", label, entry["name"], entry.get("cover"), entry.get("time", ""))
    # For single-format years, draw the remaining picks from the saved rankings.
    for position in range(1, 5):
        if len(choices) >= 5:
            break
        for kind, label, rows in groups:
            if position < len(rows):
                add_ranked(kind, f"{label} #{position + 1}", rows[position])
        if position < len(artists):
            artist = artists[position]
            add("music", f"Artist #{position + 1}", artist["name"], artist.get("cover"), artist.get("time", ""))
    return choices[:5]


def _share_card(data, year, breakdown):
    """Expose just the content needed to draw the personal card in the browser."""
    runs = (data.get("series") or {}).get("marathons", [])
    return {
        "year": year,
        "total": breakdown.get("total", ""),
        "slices": [{"color": row["color"], "share": row["share"]} for row in breakdown.get("rows", [])],
        "days": data.get("active_days", 0),
        "activities": data.get("activity_count", 0),
        "streak": data.get("longest_streak", 0),
        "favorites": _card_favorites(data),
        "profile": (data.get("personality") or data.get("habits") or {}).get("name"),
        "marathon": runs[0]["title"] if runs else "",
        "episodes": runs[0]["count"] if runs else 0,
        "peak": data.get("peak_month", ""),
    }


def _evolution_chapter(data):
    comparison = data.get("comparison") or {}
    if not comparison:
        return []
    rows = list(comparison.get("evolution", []))
    artists = (data.get("music") or {}).get("artist_evolution")
    if artists and not data.get("spotify_incomplete"):
        rows.append(artists)
    return rows


def _discovery_chapter(data):
    """Combine saved counts so a music-only refresh also updates the chapter."""
    groups = list(data.get("discoveries", []))
    listening = data.get("music") or {}
    artists = listening.get("artist_discovery")
    if artists and not data.get("spotify_incomplete"):
        groups.append(artists)
    new = sum(group["new"] for group in groups)
    if not new:
        return None
    total = sum(group["total"] for group in groups)
    return {
        "new": new, "returning": total - new, "share": round(100 * new / total, 1),
        "picks": [group for group in groups if group["new"]],
        "music_excluded": bool(listening and (not artists or data.get("spotify_incomplete"))),
    }


def _monthly_chart(data):
    """Prepare both scales from the snapshot; keep the original chart for older years."""
    months = data.get("months", [])
    if not months or "activities" not in months[0]:
        return None
    music_ms = (data.get("music") or {}).get("monthly_ms", [0] * 12)
    modes = {}
    for mode in ("time", "activities"):
        values = []
        for i, month in enumerate(months):
            if mode == "time":
                amounts = {key: minutes * 60000 for key, minutes in month["minutes"].items()}
                amounts["music"] = music_ms[i]
            else:
                amounts = month["activities"]
            values.append(amounts)
        totals = [sum(row.values()) for row in values]
        peak = max(totals)
        if not peak:
            continue
        categories = [key for key in FORMATS if any(row.get(key) for row in values)]
        bars = []
        for i, amounts in enumerate(values):
            slices = []
            for key in categories:
                amount = amounts.get(key, 0)
                label, color = FORMATS[key]
                slices.append({
                    "label": label, "color": color,
                    "height": round(100 * amount / peak, 5),
                    "value": music.duration(amount) if mode == "time" else f"{amount:,}",
                })
            bars.append({
                "month": month_name[i + 1], "label": months[i]["label"],
                "total": music.duration(totals[i]) if mode == "time" else f"{totals[i]:,}",
                "slices": slices,
            })
        modes[mode] = {"peak": totals.index(peak), "bars": bars}
    return modes


def _time_breakdown(data, period_days):
    """Derive the chart from saved category totals, including older recaps."""
    groups = {g["label"]: g.get("minutes", 0) for g in data.get("counts", [])}
    listening = data.get("music") or {}
    music_ms = listening.get("ms", listening.get("minutes", 0) * 60000)
    rows = []

    def add(icon, label, color, ms):
        if ms:
            rows.append({"icon": icon, "label": label, "color": color, "ms": ms})

    def split(field, fallback, categories):
        # Older snapshots can contain an aggregate without its per-category times.
        subtotal = sum(minutes for _, _, _, minutes in categories)
        saved = data.get(field, subtotal)
        if saved != subtotal:
            icon, label, color = fallback
            add(icon, label, color, saved * 60000)
            return
        for icon, label, color, minutes in categories:
            add(icon, label, color, minutes * 60000)

    split("estimated_minutes", ("tv", "Watch time", "#ae9bff"), [
        ("tv", *FORMATS["tv"], groups.get("Episodes watched", 0)),
        ("movie", *FORMATS["movie"], groups.get("Movies watched", 0)),
        ("youtube", *FORMATS["youtube"], groups.get("YouTube videos watched", 0)),
    ])
    reading = sum(groups.get(name, 0) for name in ("Book reading sessions", "Comic issues read", "Manga chapters read"))
    split("recorded_minutes", ("game", "Games & reading", "#71cbff"), [
        ("game", *FORMATS["game"], groups.get("Play sessions", 0)),
        ("book", *FORMATS["book"], reading),
    ])
    add("music", *FORMATS["music"], music_ms)
    total = sum(row["ms"] for row in rows)
    if not total:
        return {}

    rows.sort(key=lambda row: -row["ms"])
    # Allocate the remaining tenths to the largest fractions after truncation.
    tenths = [row["ms"] * 1000 // total for row in rows]
    order = sorted(range(len(rows)), key=lambda i: rows[i]["ms"] * 1000 % total, reverse=True)
    for i in order[:1000 - sum(tenths)]:
        tenths[i] += 1
    elapsed = 0
    for row, units in zip(rows, tenths, strict=True):
        row["offset"] = round(-100 * elapsed / total, 5)
        row["share"] = round(100 * row["ms"] / total, 5)
        row["percent"] = units / 10
        ms = row["ms"]
        row["days"] = ms / 86400000
        row["time"] = minutes_to_hhmm(ms // 60000) if ms >= 60000 else music.duration(ms)
        elapsed += row["ms"]
    average = max(1, round(total / max(period_days, 1)))
    return {
        "rows": rows,
        "total": minutes_to_hhmm(total // 60000) if total >= 60000 else music.duration(total),
        "days": total / 86400000,
        "workdays": total / 28800000,
        "films": total / 7200000,
        "average": music.duration(average),
        "period_days": period_days,
    }


def _chapters(data):
    """Keep rankings in one chapter, including on snapshots from older releases."""
    covers = []
    series_top = []
    library = []
    reading = []
    games = None
    movies = None
    for item in data.get("favorites", []):
        if item.get("image") and item["image"] not in covers:
            covers.append(item["image"])
    rankings = (data.get("music") or {}).get("rankings", {}).get("ms", {})
    for kind in ("Artists", "Albums", "Tracks"):
        rows = rankings.get(kind) or []
        artwork = rows[0].get("cover") if rows else None
        if artwork and artwork not in covers:
            covers.append(artwork)
            break
    for group in data.get("counts", []):
        if group.get("reading_days"):
            reading.append(group)
        elif group.get("label") == "Play sessions" and data.get("gaming"):
            games = group
        elif group.get("label") == "Movies watched" and data.get("cinema"):
            movies = group
        elif not (group.get("label") == "Episodes watched" and data.get("series")):
            library.append(group)
        if group.get("label") == "Episodes watched":
            series_top = group.get("top", [])
        for item in group.get("top", []):
            if item.get("image") and item["image"] not in covers:
                covers.append(item["image"])
    return {
        "covers": covers[:6],
        "hero_image": next((row["background"] for row in data.get("favorites", [])
                            if row.get("background")), covers[0] if covers else ""),
        "series_top": series_top,
        "library": library,
        "reading": reading,
        "games": games,
        "movies": movies,
    }


@login_required
@require_GET
def artwork(request, year, pk):
    image = get_object_or_404(
        WrappedArtwork, pk=pk, recap__year=year, recap__user=request.user, recap__is_preview=False,
    )
    return HttpResponse(bytes(image.jpeg), content_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})


@login_required
@never_cache
@require_GET
def publication_status(request, year):
    ready = AnnualWrapped.objects.filter(user=request.user, year=year, is_preview=False).exists()
    failed = not ready and WrappedGeneration.objects.filter(
        user=request.user, year=year, state=WrappedGeneration.State.FAILED,
    ).exists()
    return JsonResponse({"ready": ready, "failed": failed})


@login_required
@require_POST
def save_position(request, year):
    recap = get_object_or_404(AnnualWrapped, user=request.user, year=year, is_preview=False)
    revision = recap_version(recap)
    if request.POST.get("revision") != revision:
        return HttpResponse(status=409)
    try:
        index = int(request.POST["index"])
        count = int(request.POST["count"])
    except (KeyError, ValueError):
        return HttpResponse(status=400)
    if not 0 <= index < count <= 1000:
        return HttpResponse(status=400)
    position = index if index < count - 1 else 0
    AnnualWrapped.objects.filter(pk=recap.pk).update(
        reading_position=f"{revision}:{count}:{position}"
    )
    return HttpResponse(status=204)


@never_cache
@require_GET
def wrapped(request, year=None):
    """Render the signed-in user's saved recap or publication date."""
    today = timezone.localdate()
    featured = featured_year(today, request.user)
    year = featured if year is None else year
    recaps = AnnualWrapped.objects.filter(user=request.user).order_by("-year")
    recap = recaps.filter(year=year).first()
    if recap is None and year not in (featured, today.year):
        raise Http404
    archive = set(recaps.values_list("year", flat=True))
    archive.add(featured)
    return render_recap(request, recap, year, archive=archive)


def render_recap(request, recap, year, *, archive=None, review=None):
    """Show the same chapters for a saved recap and an uncommitted preview."""
    today = timezone.localdate()
    release = publication_date(year)
    archive = archive or set()
    archive.add(year)
    data = {}
    if recap:
        data = recap.data if recap.is_preview else local_artwork(recap)
    zone = timezone.get_default_timezone()
    scheduled = datetime.combine(release, time(3, 15), tzinfo=zone)
    period_start = date(year, 1, 1)
    breakdown = _time_breakdown(data, (recap.period_end - period_start).days + 1) if recap else {}
    total_time = breakdown.get("total", "")
    return render(
        request,
        "app/wrapped.html",
        {
            "recap": recap,
            "revision": recap_version(recap) if recap and not review and not recap.is_preview else "",
            "review": review,
            "data": data,
            "share_card": _share_card(data, year, breakdown),
            "discoveries": _discovery_chapter(data),
            "evolution": _evolution_chapter(data),
            "opening_title": _opening_title(data),
            "closing_line": _closing_line(data),
            "youtube_categories": youtube_categories_by_time(data.get("youtube_categories") or []),
            **_chapters(data),
            "total_time": total_time,
            "breakdown": breakdown,
            "monthly_chart": _monthly_chart(data),
            "year": year,
            "period_start": period_start,
            "publication_date": release,
            "scheduled": scheduled,
            "server_zone": str(zone),
            "scheduled_time": scheduled.strftime("%H:%M"),
            "waiting_for_job": timezone.now() >= scheduled,
            "days_to_release": (release - today).days,
            "previous_wrapped": max((y for y in archive if y < year), default=None),
            "is_pending": today >= release,
            "archive": sorted(archive, reverse=True) if len(archive) > 1 else [],
        },
    )
