import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class PlexImportSettings(models.Model):
    """Opt in to library additions independently of playback tracking."""

    class Interval(models.IntegerChoices):
        """Hours between full library checks."""

        OFF = 0, "Off"
        HOURLY = 1, "Every hour"
        SIX_HOURS = 6, "Every 6 hours"
        TWELVE_HOURS = 12, "Every 12 hours"
        DAILY = 24, "Every 24 hours"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    enabled = models.BooleanField(default=False)
    interval = models.PositiveSmallIntegerField(choices=Interval.choices, default=Interval.OFF)
    next_sync = models.DateTimeField(null=True, blank=True, db_index=True)
    shows = models.ManyToManyField("app.TV", blank=True)

    def __str__(self):
        """Identify the account without exposing credentials."""
        return f"Plex imports for user {self.user_id}"


class PlexEpisodeThumbnail(models.Model):
    """Keep the current still separate from episode and watch queries."""

    item = models.OneToOneField(
        "app.Item",
        related_name="plex_thumbnail",
        on_delete=models.CASCADE,
        primary_key=True,
    )
    version = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    source_hash = models.CharField(max_length=64)
    jpeg = models.BinaryField()

    def __str__(self):
        """Identify the episode without loading its metadata."""
        return f"Plex thumbnail for item {self.item_id}"


class SpotifyListen(models.Model):
    """One listen, provisional until matched with an extended history export."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    ended_at = models.DateTimeField()
    uri = models.CharField(max_length=128, blank=True)
    title = models.TextField()
    artist = models.TextField(blank=True)
    album = models.TextField(blank=True)
    ms_played = models.PositiveIntegerField()
    from_api = models.BooleanField(default=False)
    duration_ms = models.PositiveIntegerField(null=True)
    skipped = models.BooleanField(null=True)
    fingerprint = models.CharField(max_length=64)

    class Meta:
        indexes = [models.Index(fields=["user", "ended_at"])]
        constraints = [models.UniqueConstraint(fields=["user", "fingerprint"], name="unique_spotify_listen")]


class SpotifyConnection(models.Model):
    """OAuth credentials and per-user refresh preferences."""

    class Interval(models.IntegerChoices):
        MANUAL = 0, "Manual"
        QUARTER = 15, "15 minutes"
        HALF = 30, "30 minutes"
        HOURLY = 60, "1 hour"
        THREE_HOURS = 180, "3 hours"
        SIX_HOURS = 360, "6 hours"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    credentials = models.TextField()
    interval = models.PositiveSmallIntegerField(choices=Interval.choices, default=Interval.HOURLY)
    last_synced = models.DateTimeField(null=True)
    next_sync = models.DateTimeField(default=timezone.now, null=True, db_index=True)
    sync_error = models.CharField(max_length=180, blank=True)


class YouTubeWatchSync(models.Model):
    """Durable, independent deliveries of a user's watched video to each service."""

    class Target(models.TextChoices):
        """External watched-state destinations."""

        TUBEARCHIVIST = "tubearchivist", "TubeArchivist"
        PLEX = "plex", "Plex"
        INVIDIOUS = "invidious", "Invidious"

    class Status(models.TextChoices):
        """Delivery states for each destination."""

        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    youtube_id = models.CharField(max_length=11)
    title = models.CharField(max_length=255)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    target = models.CharField(max_length=16, choices=Target.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    plex_library = models.CharField(max_length=255, blank=True, default="")
    plex_rating_key = models.CharField(max_length=32, blank=True, default="")
    plex_echo_until = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    locked_until = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Keep one durable destination record per user and external video."""

        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["requested_by", "youtube_id", "target"], name="unique_youtube_watch_delivery",
        )]


class TubeArchivistDeletion(models.Model):
    """Persist deletion jobs and prevent automatic reimport of deleted videos."""

    class Status(models.TextChoices):
        """External synchronization states."""

        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    youtube_id = models.CharField(max_length=11, unique=True)
    title = models.CharField(max_length=255)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
    )
    file_deleted = models.BooleanField(default=False)
    ta_completed_at = models.DateTimeField(null=True, blank=True)
    plex_library = models.CharField(max_length=255, blank=True, default="")
    plex_scan_requested_at = models.DateTimeField(null=True, blank=True)
    ignore_requested_at = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    locked_until = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Display the most recent operations first."""

        ordering = ["-created_at"]

    def __str__(self):
        """Identify the external video and its synchronization state."""
        return f"{self.youtube_id}: {self.get_status_display()}"
