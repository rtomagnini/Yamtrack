"""Read the current Spotify history on demand without retaining listening data."""

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from integrations.models import SpotifyConnection

SCOPE = "user-read-recently-played"
STATE = "spotify_oauth_state"


def configured():
    return bool(settings.SPOTIFY_CLIENT_ID and settings.SPOTIFY_CLIENT_SECRET and settings.SPOTIFY_REDIRECT_URI)


def _cipher(user):
    # Bind the encrypted credentials to this user and the server's Spotify app.
    key = hashlib.sha256(f"spotify:{user.pk}:{settings.SPOTIFY_CLIENT_SECRET}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


class SpotifyError(Exception):
    """A message safe to display without exposing the OAuth response."""


def _request(method, url, **kwargs):
    try:
        response = requests.request(method, url, timeout=10, allow_redirects=False, **kwargs)
        if response.status_code == 429:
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
    if not configured() or request.build_absolute_uri(reverse("spotify_callback")) != settings.SPOTIFY_REDIRECT_URI:
        messages.error(request, "Open Yamtrack at the address configured for the Spotify callback.")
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
        user=request.user, defaults={"credentials": _cipher(request.user).encrypt(json.dumps(tokens).encode()).decode()},
    )
    return redirect("spotify_recent")


@require_POST
def disconnect(request):
    request.session.pop(STATE, None)
    SpotifyConnection.objects.filter(user=request.user).delete()
    messages.success(request, "Spotify disconnected from Yamtrack.")
    return redirect("integrations")


@never_cache
@require_GET
def recent(request):
    connection = SpotifyConnection.objects.filter(user=request.user).first()
    if not connection or not configured():
        return redirect("integrations")
    cipher = _cipher(request.user)
    try:
        tokens = json.loads(cipher.decrypt(connection.credentials.encode()))
        if tokens["expires"] <= time.time() + 60:
            tokens = _tokens(grant_type="refresh_token", refresh_token=tokens["refresh"])
            # Do not recreate a connection removed while Spotify was responding.
            updated = SpotifyConnection.objects.filter(pk=connection.pk, credentials=connection.credentials).update(
                credentials=cipher.encrypt(json.dumps(tokens).encode()).decode(),
            )
            if not updated:
                return redirect("integrations")
        result = _request(
            "GET", "https://api.spotify.com/v1/me/player/recently-played",
            headers={"Authorization": "Bearer " + tokens["access"]}, params={"limit": 50},
        )
    except InvalidToken:
        messages.error(request, "Spotify credentials have changed. Please reconnect.")
        return redirect("integrations")
    except SpotifyError as exc:
        messages.error(request, str(exc))
        return redirect("integrations")

    tracks = []
    for item in result.get("items", []):
        track = item.get("track") or {}
        if track.get("type") != "track" or not track.get("id"):
            continue
        tracks.append({
            "id": track["id"], "name": track["name"],
            "artists": ", ".join(artist["name"] for artist in track.get("artists", [])),
            "played": parse_datetime(item["played_at"]),
        })
    return render(request, "integrations/spotify.html", {"tracks": tracks})
