from django.urls import path, register_converter

from app import converters, views, views_metadata, views_music, views_wrapped, views_youtubes

register_converter(converters.MediaTypeChecker, "media_type")
register_converter(converters.SourceChecker, "source")


urlpatterns = [
    path("metadata/edit/<source:source>/<media_type:media_type>/<str:media_id>", views_metadata.edit_metadata, name="metadata_edit"),
    path("youtubes", views_youtubes.youtubes_view, name="youtubes"),
    path("youtubes/<int:video_id>/comments", views_youtubes.youtube_comments, name="youtube_comments"),
    path("", views.home, name="home"),
    path("medialist/<media_type:media_type>", views.media_list, name="medialist"),
    path("search/suggestions", views.library_suggestions, name="library_suggestions"),
    path("search", views.media_search, name="search"),
    path(
        "details/<source:source>/youtube/<str:media_id>/<str:title>",
        views.youtube_channel_details,
        name="youtube_channel_details",
    ),
    path(
        "details/<source:source>/<media_type:media_type>/<str:media_id>/<str:title>",
        views.media_details,
        name="media_details",
    ),
    path(
        "details/<source:source>/tv/<str:media_id>/<str:title>/season/<int:season_number>",
        views.season_details,
        name="season_details",
    ),
    path(
        "update-score/<media_type:media_type>/<int:instance_id>",
        views.update_media_score,
        name="update_media_score",
    ),
    path(
        "details/sync/<source:source>/<media_type:media_type>/<str:media_id>",
        views.sync_metadata,
        name="sync_metadata",
    ),
    path(
        "details/sync/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.sync_metadata,
        name="sync_metadata",
    ),
    path(
        "track_modal/<source:source>/<media_type:media_type>/<str:media_id>",
        views.track_modal,
        name="track_modal",
    ),
    path(
        "track_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.track_modal,
        name="track_modal",
    ),
    path(
        "progress_edit/<media_type:media_type>/<int:instance_id>",
        views.progress_edit,
        name="progress_edit",
    ),
    path("media_save", views.media_save, name="media_save"),
    path("media_delete", views.media_delete, name="media_delete"),
    path("episode/undo", views.undo_watch, name="undo_watch"),
    path("episode_save", views.episode_save, name="episode_save"),
    path("episode_skip/<int:season_id>", views.episode_skip, name="episode_skip"),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>/<int:episode_number>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "media/history/<str:media_type>/<int:history_id>/delete/",
        views.delete_history_record,
        name="delete_history_record",
    ),
    path("create", views.create_entry, name="create_entry"),
    path("api/youtube/metadata", views.youtube_metadata, name="youtube_metadata"),
    path("api/atresplayer/metadata", views.atresplayer_metadata, name="atresplayer_metadata"),
    path("api/extract-metadata", views.extract_url_metadata, name="extract_url_metadata"),
    path("api/youtube/video/<int:video_id>/delete/", views.delete_youtube_video, name="delete_youtube_video"),
    path("search/parent_tv", views.search_parent_tv, name="search_parent_tv"),
    path(
        "search/parent_season",
        views.search_parent_season,
        name="search_parent_season",
    ),
    path(
        "get_next_episode_number",
        views.get_next_episode_number,
        name="get_next_episode_number",
    ),
    path("statistics", views.statistics, name="statistics"),
    path("statistics/timeline/", views.statistics_timeline, name="statistics_timeline"),
    path("statistics/music/", views_music.timeline, name="music_timeline"),
    path("wrapped/<int:year>/music/", views_music.wrapped_music, name="wrapped_music"),
    path("wrapped/<int:year>/rebuild/", views_music.rebuild, name="wrapped_rebuild"),
    path("wrapped/<int:year>/review/<uuid:job>/", views_music.review, name="wrapped_review"),
    path("wrapped/<int:year>/backup/<int:backup_id>/", views_music.review, name="wrapped_backup"),
    path("wrapped", views_wrapped.wrapped, name="wrapped"),
    path("wrapped/<int:year>", views_wrapped.wrapped, name="wrapped_year"),
    path("wrapped/<int:year>/position", views_wrapped.save_position, name="wrapped_position"),
    path("wrapped/<int:year>/status", views_wrapped.publication_status, name="wrapped_status"),
    path("wrapped/<int:year>/artwork/<int:pk>", views_wrapped.artwork, name="wrapped_artwork"),
    path("game-sessions/<int:game_id>", views.game_sessions, name="game_sessions"),
    path("game-sessions/<int:game_id>/delete/<str:session_kind>/<int:session_id>", views.delete_game_session, name="delete_game_session"),
]
