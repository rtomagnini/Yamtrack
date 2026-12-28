"""Refresh Spotify tracks and resolve durations for imported history."""

import base64
import hashlib
import json
import secrets
import time
import uuid
from datetime import timedelta
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from integrations.imports.spotify import FIELDS, STANDARD_FIELDS, save_recent
from integrations.models import SpotifyConnection, SpotifyListen
from integrations.tasks import import_spotify

SCOPE = "user-read-recently-played"
STATE = "spotify_oauth_state"


@require_POST
def upload(request):
    file = request.FILES.get("history")
    if not file or file.size > 18 * 1024 * 1024:
        return JsonResponse({"error": "Select a JSON file up to 18 MB per batch."}, status=400)
    try:
        rows = json.loads(file.read().decode("utf-8-sig"))
    except (ValueError, RecursionError):
        rows = None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000 or not any(
        isinstance(row, dict) and (
            ("ts" in row and "ms_played" in row) or all(key in row for key in STANDARD_FIELDS)
        ) for row in rows
    ):
        return JsonResponse({"error": "Choose a Spotify music history JSON (standard or extended)."}, status=400)
    # Keep raw files and private fields out of Celery's stored arguments.
    clean = [
        {key: row[key] for key in FIELDS if key in row and type(row[key]) in (str, int, bool, type(None))}
        if isinstance(row, dict) else {} for row in rows
    ]
    job = uuid.uuid4()
    key = f"spotify-import:{request.user.pk}:{job}"
    cache.set(key, clean, timeout=3600)
    try:
        import_spotify.delay(user_id=request.user.pk, job=str(job))
    except Exception:
        cache.delete(key)
        return JsonResponse({"error": "Could not queue import. Please retry."}, status=503)
    return JsonResponse({"url": reverse("spotify_progress", args=[job])}, status=202)


@never_cache
@require_GET
def progress(request, job):
    key = f"spotify-import:{request.user.pk}:{job}"
    if cache.has_key(key):
        return JsonResponse({"pending": True})
    result = cache.get(key + ":result")
    if result:
        return JsonResponse(result)
    return JsonResponse({"error": "Import expired. Check Import History."}, status=404)


def configured():
    return bool(settings.SPOTIFY_CLIENT_ID and settings.SPOTIFY_CLIENT_SECRET and settings.SPOTIFY_REDIRECT_URI)


def _cipher(user):
    # Bind the encrypted credentials to this user and the server's Spotify app.
    key = hashlib.sha256(f"spotify:{user.pk}:{settings.SPOTIFY_CLIENT_SECRET}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


class SpotifyError(Exception):
    """A message safe to display without exposing the OAuth response."""


def _request(method, url, **kwargs):
    if cache.get("spotify:pause") and url.startswith("https://api.spotify.com/"):
        raise SpotifyError("Spotify rate limit reached. Try again later.")
    try:
        response = requests.request(method, url, timeout=10, allow_redirects=False, **kwargs)
        if response.status_code == 404 and ("/v1/tracks/" in url or "/v1/artists/" in url):
            return {}
        if response.status_code == 429:
            retry = response.headers.get("Retry-After", "60")
            cache.set("spotify:pause", True, max(60, int(retry) if str(retry).isdigit() else 60))
            raise SpotifyError("Spotify rate limit reached. Try again later.")
        if response.status_code in (400, 401, 403):
            raise SpotifyError("Spotify denied access. Check your app permissions and reconnect.")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        raise SpotifyError("Could not reach Spotify. Try again later.") from exc


def _tokens(**data):
    result = _request(
        "POST", "https://accounts.spotify.com/api/token",
        auth=(settings.SPOTIFY_CLIENT_ID, settings.SPOTIFY_CLIENT_SECRET), data=data,
    )
    refresh = result.get("refresh_token") or data.get("refresh_token")
    if not result.get("access_token") or not refresh or SCOPE not in result.get("scope", SCOPE).split():
        raise SpotifyError("Please reconnect and grant access to recently played tracks.")
    return {
        "access": result["access_token"], "refresh": refresh,
        "expires": time.time() + result.get("expires_in", 3600),
    }


@require_POST
def connect(request):
    if not configured():
        messages.error(request, "Spotify integration is not configured on this server.")
        return redirect("integrations")
    state = secrets.token_urlsafe(32)
    request.session[STATE] = [state, time.time()]
    return redirect("https://accounts.spotify.com/authorize?" + urlencode({
        "client_id": settings.SPOTIFY_CLIENT_ID, "response_type": "code",
        "redirect_uri": settings.SPOTIFY_REDIRECT_URI, "scope": SCOPE, "state": state,
    }))


@never_cache
@require_GET
def callback(request):
    state, issued = request.session.pop(STATE, ["", 0])
    if (not configured() or not state or time.time() - issued > 600
            or not secrets.compare_digest(state.encode(), request.GET.get("state", "").encode())):
        messages.error(request, "Spotify authorization expired or invalid. Please try again.")
        return redirect("integrations")
    if not request.GET.get("code") or "error" in request.GET:
        messages.info(request, "Spotify authorization cancelled.")
        return redirect("integrations")
    try:
        tokens = _tokens(grant_type="authorization_code", code=request.GET["code"],
                         redirect_uri=settings.SPOTIFY_REDIRECT_URI)
    except SpotifyError as exc:
        messages.error(request, str(exc))
        return redirect("integrations")
    SpotifyConnection.objects.update_or_create(
        user=request.user, defaults={
            "credentials": _cipher(request.user).encrypt(json.dumps(tokens).encode()).decode(),
            "last_synced": None, "next_sync": timezone.now(), "sync_error": "",
        },
    )
    return redirect("spotify_recent")


@require_POST
def disconnect(request):
    request.session.pop(STATE, None)
    connection = SpotifyConnection.objects.filter(user=request.user).first()
    if connection:
        cache.delete(_recent_key(connection))
    SpotifyConnection.objects.filter(user=request.user).delete()
    messages.success(request, "Spotify disconnected from Yamtrack.")
    return redirect("integrations")


def _next_sync(minutes):
    return timezone.now() + timedelta(minutes=minutes) if minutes else None


@require_POST
def interval(request):
    try:
        minutes = SpotifyConnection.Interval(int(request.POST.get("interval", "")))
    except ValueError:
        messages.error(request, "Choose a valid refresh interval.")
        return redirect("integrations")
    if SpotifyConnection.objects.filter(user=request.user).update(interval=minutes, next_sync=_next_sync(minutes)):
        messages.success(request, "Spotify refresh preference saved.")
    return redirect("integrations")


COVER_TTL = 30 * 86400


def _cover_key(user_id, track_id):
    return f"spotify:cover:{user_id}:{track_id}"


def track_covers(user, uris, *, snapshot=None):
    """Resolve artwork for a page of listens in one cache read."""
    keys = {}
    for uri in uris:
        track_id = uri.removeprefix("spotify:track:")
        if track_id != uri and track_id.isascii() and track_id.isalnum():
            keys[uri] = _cover_key(user.pk, track_id)
    cached = cache.get_many(list(keys.values()))
    covers = {uri: cached[key] for uri, key in keys.items() if key in cached}
    if len(covers) < len(keys):
        if snapshot is None:
            snapshot = recent_snapshot(user)
        for track in (snapshot or {}).get("tracks") or []:
            if track.get("cover"):
                covers["spotify:track:" + track["id"]] = track["cover"]
    return covers


def _artist_key(user_id, name):
    return f"spotify:artist:{user_id}:{hashlib.sha256(name.encode()).hexdigest()}"


def ranking_covers(user, rankings, snapshot):
    """Render from cache and leave missing artwork for the periodic Spotify worker."""
    entries = [(kind, row, row.pop("art_uri", None)) for groups in rankings.values()
               for kind, group in groups.items() for row in group]
    covers = track_covers(user, {uri for _, _, uri in entries if uri}, snapshot=snapshot or {})
    artists = {_artist_key(user.pk, row["name"]) for kind, row, _ in entries if kind == "Artists"}
    portraits = cache.get_many(artists)
    recent = (snapshot or {}).get("tracks") or []
    albums = {(t.get("album"), t.get("artists")): t["cover"] for t in recent if t.get("cover")}
    pending = {}
    for kind, row, uri in entries:
        artist = row["name"] if kind == "Artists" else ""
        key = _artist_key(user.pk, artist) if artist else None
        if artist:
            row["cover"] = portraits.get(key)
        else:
            row["cover"] = covers.get(uri)
            if not row["cover"] and kind == "Albums":
                row["cover"] = albums.get((row["name"], row["artist"]))
        track_id = (uri or "").removeprefix("spotify:track:")
        if (snapshot and not row["cover"] and key not in portraits
                and len(track_id) == 22 and track_id.isascii() and track_id.isalnum()):
            pending[track_id] = artist or pending.get(track_id, "")
    if pending:
        key = f"spotify:artwork:{user.pk}"
        cache.set(key, {**(cache.get(key) or {}), **pending}, timeout=3600)


def fill_ranking_covers(connection):
    """Limit metadata requests per worker tick, honoring Spotify's shared backoff."""
    user_id = connection.user_id
    queue_key = f"spotify:artwork:{user_id}"
    pending = cache.get(queue_key) or {}
    if not pending:
        return
    keys = {
        track_id: _artist_key(user_id, artist) if artist else _cover_key(user_id, track_id)
        for track_id, artist in pending.items()
    }
    cached = cache.get_many(keys.values())
    if all(key in cached for key in keys.values()):
        cache.delete(queue_key)
        return
    headers = None
    remaining = 3
    for track_id, artist in pending.items():
        if not remaining or cache.get("spotify:pause"):
            break
        key = keys[track_id]
        if key in cached or not cache.add(key + ":lookup", True, timeout=900):
            continue
        remaining -= 1
        if headers is None:
            headers = {"Authorization": "Bearer " + _access_token(connection)}
        track = _request("GET", f"https://api.spotify.com/v1/tracks/{track_id}", headers=headers)
        images = (track.get("album") or {}).get("images") or []
        if images:
            cache.set(_cover_key(user_id, track_id), images[-1]["url"], timeout=COVER_TTL)
        if artist:
            credits = track.get("artists") or []
            credit = next((a for a in credits if a.get("name") == artist), None)
            if not credit and credits and artist == ", ".join(a["name"] for a in credits):
                credit = credits[0]
            artist_id = (credit or {}).get("id") or ""
            if len(artist_id) == 22 and artist_id.isascii() and artist_id.isalnum():
                profile = _request("GET", f"https://api.spotify.com/v1/artists/{artist_id}", headers=headers)
                portraits = profile.get("images") or []
                if portraits:
                    cache.set(key, portraits[-1]["url"], timeout=COVER_TTL)
                    continue
            cache.set(key, "", timeout=86400)


def _recent_key(connection):
    stamp = connection.last_synced.timestamp() if connection.last_synced else 0
    return f"spotify-recent:{connection.pk}:{stamp}"


def recent_snapshot(user):
    """Share the last successful refresh without a Spotify request on page load."""
    connection = SpotifyConnection.objects.filter(user=user).only("last_synced", "sync_error").first()
    if not connection:
        return None
    tracks = cache.get(_recent_key(connection)) if connection.last_synced else None
    return {"tracks": tracks, "updated": connection.last_synced, "error": connection.sync_error}


def _access_token(connection):
    cipher = _cipher(connection.user)
    try:
        tokens = json.loads(cipher.decrypt(connection.credentials.encode()))
        if tokens["expires"] <= time.time() + 60:
            tokens = _tokens(grant_type="refresh_token", refresh_token=tokens["refresh"])
            # Do not recreate a connection removed while Spotify was responding.
            renewed = cipher.encrypt(json.dumps(tokens).encode()).decode()
            updated = SpotifyConnection.objects.filter(pk=connection.pk, credentials=connection.credentials).update(
                credentials=renewed,
            )
            if not updated:
                raise SpotifyError("Spotify connection changed. Please refresh.")
            connection.credentials = renewed
        return tokens["access"]
    except InvalidToken as exc:
        raise SpotifyError("Spotify credentials have changed. Please reconnect.") from exc

def fill_durations(connection):
    """Resolve a small batch outside the page request, once per distinct track."""
    rows = SpotifyListen.objects.filter(user_id=connection.user_id, duration_ms=None)
    uris = list(rows.filter(uri__startswith="spotify:track:").values_list("uri", flat=True).distinct()[:10])
    if not uris or cache.get("spotify:pause"):
        return
    headers = {"Authorization": "Bearer " + _access_token(connection)}
    for uri in uris:
        track_id = uri.removeprefix("spotify:track:")
        duration = 0
        if len(track_id) == 22 and track_id.isascii() and track_id.isalnum():
            track = _request("GET", f"https://api.spotify.com/v1/tracks/{track_id}", headers=headers)
            duration = track.get("duration_ms") or 0
            images = (track.get("album") or {}).get("images") or []
            if images:
                cache.set(_cover_key(connection.user_id, track_id), images[-1]["url"], timeout=COVER_TTL)
            album = (track.get("album") or {}).get("name")
            if album:
                rows.filter(uri=uri, album="").update(album=album)
        rows.filter(uri=uri).update(duration_ms=duration)


def _load_tracks(connection):
    result = _request(
        "GET", "https://api.spotify.com/v1/me/player/recently-played",
        headers={"Authorization": "Bearer " + _access_token(connection)}, params={"limit": 50},
    )
    tracks = []
    seen = set()
    for item in result.get("items", []):
        track = item.get("track") or {}
        if track.get("type") != "track" or not track.get("id"):
            continue
        played = parse_datetime(item["played_at"])
        key = (track["id"], played)
        if not played or key in seen:
            continue
        seen.add(key)
        images = (track.get("album") or {}).get("images") or []
        tracks.append({
            "album": (track.get("album") or {}).get("name") or "",
            "duration_ms": track.get("duration_ms") or 0,
            "cover": images[-1]["url"] if images else "",
            "id": track["id"], "name": track["name"],
            "artists": ", ".join(artist["name"] for artist in track.get("artists", [])),
            "played": played,
        })
    return tracks


def refresh(pk, *, scheduled=False, wrapped_cutoff=None):
    lock = f"spotify-refresh:{pk}"
    if not cache.add(lock, True, timeout=90):
        raise SpotifyError("Spotify refresh already in progress.")
    try:
        connections = SpotifyConnection.objects.filter(pk=pk)
        if scheduled:
            connections = connections.filter(next_sync__lte=timezone.now()).exclude(interval=0)
        if wrapped_cutoff is not None:
            connections = connections.exclude(interval=0).exclude(last_synced__gte=wrapped_cutoff)
        connection = connections.select_related("user").first()
        if not connection:
            return None
        try:
            tracks = _load_tracks(connection)
        except SpotifyError as exc:
            SpotifyConnection.objects.filter(pk=pk, credentials=connection.credentials,
                                             interval=connection.interval).update(
                sync_error=str(exc), next_sync=_next_sync(connection.interval),
            )
            raise
        previous = _recent_key(connection)
        connection.last_synced = timezone.now()
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=connection.user_id)
            updated = SpotifyConnection.objects.filter(
                pk=pk, credentials=connection.credentials, interval=connection.interval,
            ).update(last_synced=connection.last_synced, next_sync=_next_sync(connection.interval), sync_error="")
            if not updated:
                return None
            save_recent(tracks, connection.user_id)
        cache.set(_recent_key(connection), tracks, timeout=8 * 3600)
        cache.set_many({
            _cover_key(connection.user_id, track["id"]): track["cover"]
            for track in tracks if track.get("cover")
        }, timeout=COVER_TTL)
        cache.delete(previous)
        return tracks
    finally:
        cache.delete(lock)


@never_cache
@require_http_methods(["GET", "POST"])
def recent(request):
    connection = SpotifyConnection.objects.filter(user=request.user).first()
    if not connection or not configured():
        return redirect("integrations")
    tracks = cache.get(_recent_key(connection))
    if tracks is None or request.method == "POST":
        try:
            tracks = refresh(connection.pk)
        except SpotifyError as exc:
            messages.error(request, str(exc))
        if tracks is None:
            return redirect("integrations")
        connection.refresh_from_db(fields=["last_synced"])
    return render(request, "integrations/spotify.html", {"tracks": tracks, "updated": connection.last_synced})
