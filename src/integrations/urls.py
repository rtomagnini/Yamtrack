from django.urls import path

from integrations import spotify, tubearchivist_views, views, youtube_watched_views
from integrations.plex_thumbnails import thumbnail_view

urlpatterns = [
    path("plex/thumbnail/<uuid:version>.jpg", thumbnail_view, name="plex_thumbnail"),
    path("spotify/interval/", spotify.interval, name="spotify_interval"),
    path("spotify/import/", spotify.upload, name="spotify_import"),
    path("spotify/import/<uuid:job>/", spotify.progress, name="spotify_progress"),
    path("spotify/connect/", spotify.connect, name="spotify_connect"),
    path("spotify/callback/", spotify.callback, name="spotify_callback"),
    path("spotify/recent/", spotify.recent, name="spotify_recent"),
    path("spotify/disconnect/", spotify.disconnect, name="spotify_disconnect"),
    path("youtube-watched/", youtube_watched_views.watched_status, name="youtube_watched_status"),
    path("youtube-watched/<int:job_id>/retry/", youtube_watched_views.retry_watched, name="youtube_watched_retry"),
    path("tubearchivist/", tubearchivist_views.deletion_status, name="tubearchivist_status"),
    path(
        "tubearchivist/<int:job_id>/retry/",
        tubearchivist_views.retry_deletion,
        name="tubearchivist_retry",
    ),
    path("trakt-oauth", views.trakt_oauth, name="trakt_oauth"),
    path("import/trakt", views.import_trakt, name="import_trakt"),
    path("simkl-oauth", views.simkl_oauth, name="simkl_oauth"),
    path("import/simkl", views.import_simkl, name="import_simkl"),
    path("import/mal", views.import_mal, name="import_mal"),
    path("import/anilist", views.import_anilist, name="import_anilist"),
    path("import/kitsu", views.import_kitsu, name="import_kitsu"),
    path("import/yamtrack", views.import_yamtrack, name="import_yamtrack"),
    path("import/hltb", views.import_hltb, name="import_hltb"),
    path("import/steam", views.import_steam, name="import_steam"),
    path("import/imdb", views.import_imdb, name="import_imdb"),
    path("import/goodreads", views.import_goodreads, name="import_goodreads"),
    path("export/csv", views.export_csv, name="export_csv"),
    path(
        "webhook/jellyfin/<str:token>",
        views.jellyfin_webhook,
        name="jellyfin_webhook",
    ),
    path(
        "webhook/plex/<str:token>",
        views.plex_webhook,
        name="plex_webhook",
    ),
    path(
        "webhook/emby/<str:token>",
        views.emby_webhook,
        name="emby_webhook",
    ),
    path(
        "webhook/tautulli/<str:token>",
        views.tautulli_webhook,
        name="tautulli_webhook",
    ),
]
