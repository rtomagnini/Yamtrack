from django import forms
from django.conf import settings

from app import media_type_config
from app.models import (
    TV,
    Anime,
    Book,
    Comic,
    Episode,
    Game,
    Item,
    Manga,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)


def get_form_class(media_type):
    """Return the form class for the media type."""
    class_name = media_type.capitalize() + "Form"
    return globals().get(class_name, None)


class CustomDurationField(forms.CharField):
    """Custom form field for duration input that accepts multiple time formats."""

    def _parse_hours_minutes(self, value):
        """Parse hours and minutes from various time formats.

        Supported formats:
        - Plain number (hours only): "5"
        - HH:MM: "5:30"
        - Nh Nmin: "5h 30min"
        - NhNmin: "5h30min"
        - Nmin: "30min"
        - Nh: "5h"
        """
        if value.isdigit():  # hours only
            return int(value), 0

        if ":" in value:  # hh:mm format
            hours, minutes = value.split(":")
            return int(hours), int(minutes)

        if " " in value:  # [n]h [n]min format
            hours, minutes = value.split(" ")
            return int(hours.strip("h")), int(minutes.strip("min"))

        if "h" in value and "min" in value:  # [n]h[n]min format
            hours, minutes = value.split("h")
            return int(hours), int(minutes.strip("min"))

        if "min" in value:  # [n]min format
            return 0, int(value.strip("min"))

        if "h" in value:  # [n]h format
            return int(value.strip("h")), 0
        msg = "Invalid time format"
        raise ValueError(msg)

    def _validate_minutes(self, minutes):
        """Validate that minutes are within acceptable range."""
        max_min = 59
        if not (0 <= minutes <= max_min):
            msg = f"Minutes must be between 0 and {max_min}."
            raise forms.ValidationError(msg)

    def clean(self, value):
        """Validate and convert the time string to total minutes."""
        cleaned_value = super().clean(value)
        if not cleaned_value:
            return 0

        try:
            hours, minutes = self._parse_hours_minutes(cleaned_value)
            self._validate_minutes(minutes)
            return hours * 60 + minutes
        except ValueError as e:
            msg = "Invalid time played format. Please use hh:mm, [n]h [n]min or [n]h[n]min format."  # noqa: E501
            raise forms.ValidationError(msg) from e


class ManualItemForm(forms.ModelForm):
    """Form for adding items to the database."""

    parent_tv = forms.ModelChoiceField(
        required=False,
        queryset=TV.objects.none(),
        empty_label="Select",
        label="Parent TV Show",
    )

    parent_season = forms.ModelChoiceField(
        required=False,
        queryset=Season.objects.none(),
        empty_label="Select",
        label="Parent Season",
    )

    youtube_url = forms.URLField(
        required=False,
        label="YouTube URL",
        help_text="Paste a YouTube URL to automatically extract episode information",
        widget=forms.URLInput(attrs={
            "placeholder": "https://www.youtube.com/watch?v=...",
            "class": "youtube-url-input",
        }),
    )

    channel_url = forms.URLField(
        required=False,
        label="YouTube Channel URL",
        help_text="Paste a YouTube channel URL to automatically extract channel information",
        widget=forms.URLInput(attrs={
            "placeholder": "https://www.youtube.com/@channelname",
            "class": "youtube-channel-input",
        }),
    )

    tmdb_id = forms.CharField(
        required=False,
        label="TMDB ID",
        help_text="Optional: Enter TMDB ID for Plex webhook integration",
        widget=forms.TextInput(attrs={
            "placeholder": "e.g., 19538",
            "class": "tmdb-id-input",
        }),
    )

    class Meta:
        """Bind form to model."""

        model = Item
        fields = [
            "media_type",
            "title",
            "image",
            "season_number",
            "episode_number",
            "air_date",
            "runtime",
            "tmdb_id",
        ]
        widgets = {
            "air_date": forms.DateInput(attrs={"type": "date"}),
            "runtime": forms.NumberInput(attrs={"placeholder": "Duration in minutes"}),
        }

    def __init__(self, *args, **kwargs):
        """Initialize the form."""
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if self.user:
            self.fields["parent_tv"].queryset = TV.objects.filter(
                user=self.user,
                item__source=Sources.MANUAL.value,
                item__media_type=MediaTypes.TV.value,
            )
            self.fields["parent_season"].queryset = Season.objects.filter(
                user=self.user,
                item__source=Sources.MANUAL.value,
                item__media_type=MediaTypes.SEASON.value,
            ).order_by('-item__season_number', 'item__title')
        self.fields["image"].required = False
        self.fields["title"].required = False

    def clean(self):
        """Validate the form."""
        cleaned_data = super().clean()
        image = cleaned_data.get("image")
        media_type = cleaned_data.get("media_type")

        if not image:
            cleaned_data["image"] = settings.IMG_NONE

        # Title not required for season/episode
        if media_type in [MediaTypes.SEASON.value, MediaTypes.EPISODE.value]:
            if media_type == MediaTypes.SEASON.value:
                parent = cleaned_data.get("parent_tv")
                if not parent:
                    self.add_error(
                        "parent_tv",
                        "Parent TV show is required for seasons",
                    )
                    return cleaned_data
                cleaned_data["title"] = parent.item.title
                cleaned_data["episode_number"] = None
            else:  # episode
                parent = cleaned_data.get("parent_season")
                if not parent:
                    self.add_error(
                        "parent_season",
                        "Parent season is required for episodes",
                    )
                    return cleaned_data
                # Keep the episode title as provided by user, don't override with parent title
                if not cleaned_data.get("title"):
                    self.add_error("title", "Episode title is required")
                cleaned_data["season_number"] = parent.item.season_number
        elif media_type == MediaTypes.YOUTUBE.value:
            # For YouTube channels, title is required (will be auto-filled from channel URL)
            if not cleaned_data.get("title"):
                self.add_error("title", "Channel title is required")
            cleaned_data["season_number"] = None
            cleaned_data["episode_number"] = None
        else:
            # For standalone media, title is required
            if not cleaned_data.get("title"):
                self.add_error("title", "Title is required for this media type")
            cleaned_data["season_number"] = None
            cleaned_data["episode_number"] = None

        return cleaned_data

    def save(self, commit=True):  # noqa: FBT002
        """Save the form and handle manual media ID generation."""
        from app.providers import youtube
        # Handle YouTube URL if provided for episodes
        youtube_url = self.cleaned_data.get("youtube_url")
        if youtube_url and self.cleaned_data.get("media_type") == MediaTypes.EPISODE.value:
            # Set the source to Manual for episodes with YouTube URLs (custom episodes)
            self.cleaned_data["source"] = Sources.MANUAL.value
            # Extraer el video_id y guardarlo en youtube_video_id
            video_id = youtube.extract_video_id(youtube_url)
        else:
            video_id = None

        # Handle YouTube Channel URL if provided for YouTube media type
        channel_url = self.cleaned_data.get("channel_url")
        if channel_url and self.cleaned_data.get("media_type") == MediaTypes.YOUTUBE.value:
            # Set the source to YouTube for channels
            self.cleaned_data["source"] = Sources.YOUTUBE.value

        # Remove non-model fields from cleaned_data
        if "youtube_url" in self.cleaned_data:
            del self.cleaned_data["youtube_url"]
        if "channel_url" in self.cleaned_data:
            del self.cleaned_data["channel_url"]

        instance = super().save(commit=False)
        instance.source = self.cleaned_data.get("source", Sources.MANUAL.value)

        if instance.media_type == MediaTypes.SEASON.value:
            parent_tv = self.cleaned_data["parent_tv"]
            instance.media_id = parent_tv.item.media_id
        elif instance.media_type == MediaTypes.EPISODE.value:
            parent_season = self.cleaned_data["parent_season"]
            instance.media_id = parent_season.item.media_id
            instance.season_number = parent_season.item.season_number
            # Guardar el youtube_video_id si corresponde
            if video_id:
                instance.youtube_video_id = video_id
        elif instance.media_type == MediaTypes.YOUTUBE.value:
            # For YouTube channels, use auto-generated media_id specific to YouTube source
            instance.media_id = Item.generate_next_id(Sources.YOUTUBE.value, instance.media_type)
        elif instance.media_type == MediaTypes.YOUTUBE_VIDEO.value:
            # YouTube videos will be handled by special logic in views.py
            # This is just a placeholder - the real logic is in create_entry view
            instance.media_id = Item.generate_next_id(Sources.YOUTUBE.value, MediaTypes.EPISODE.value)
        else:
            instance.media_id = Item.generate_manual_id(instance.media_type)

        if commit:
            instance.save()
        return instance


class ItemMetadataForm(forms.Form):
    """Personal corrections; empty fields use the original catalog value."""

    title = forms.CharField(max_length=255, required=False)
    image = forms.URLField(label="Poster / cover URL", required=False)
    runtime = forms.IntegerField(label="Runtime (minutes)", min_value=1, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "w-full bg-gray-700 text-white border border-gray-600 rounded-lg p-3"
        self.fields["image"].widget.attrs["x-model"] = "image"

    def clean_image(self):
        value = self.cleaned_data["image"]
        if value and not value.lower().startswith(("http://", "https://")):
            raise forms.ValidationError("Use an HTTP or HTTPS image URL.")
        return value


class MediaForm(forms.ModelForm):
    """Base form for all media types."""

    backdrop_sources = ()
    instance_id = forms.CharField(widget=forms.HiddenInput(), required=False)
    media_type = forms.CharField(widget=forms.HiddenInput(), required=True)
    source = forms.CharField(widget=forms.HiddenInput(), required=True)
    media_id = forms.CharField(widget=forms.HiddenInput(), required=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        item = self.instance.item if self.instance.item_id else None
        source = item.source if item else self.initial.get("source")
        if source in self.backdrop_sources:
            self.fields["backdrop_url"] = forms.URLField(
                label="Background URL", required=False, max_length=2048, assume_scheme="https",
            )
        if self._meta.model in (TV, Season, Movie) and source in (Sources.MANUAL.value, Sources.TMDB.value):
            is_tmdb = source == Sources.TMDB.value
            is_season = self._meta.model is Season
            help_text = "This ID comes from TMDB."
            if not is_tmdb:
                help_text = (
                    "Optional. Use the TMDB series ID. The parent series takes precedence."
                    if self._meta.model in (TV, Season)
                    else "Optional reference ID for this movie."
                )
            self.fields["tmdb_id"] = forms.RegexField(
                regex=r"\A[0-9]+\Z",
                max_length=Item._meta.get_field("tmdb_id").max_length,
                required=False,
                disabled=is_tmdb,
                label="TMDB series ID" if is_tmdb and is_season else "TMDB ID",
                help_text=help_text,
                widget=forms.TextInput(attrs={"inputmode": "numeric"}),
                error_messages={"invalid": "Enter a TMDB ID using digits only."},
            )
            if is_tmdb:
                self.initial["tmdb_id"] = item.media_id if item else self.initial.get("media_id")
            elif item:
                self.initial["tmdb_id"] = item.tmdb_id

    def clean_backdrop_url(self):
        value = self.cleaned_data["backdrop_url"]
        if value and not value.lower().startswith(("http://", "https://")):
            raise forms.ValidationError("Use an HTTP or HTTPS image URL.")
        return value

    def tracking_options(self):
        return [self[name] for name in ("tmdb_id", "broadcast_time") if name in self.fields]

    class Meta:
        """Define fields and input types."""

        fields = [
            "score",
            "progress",
            "status",
            "start_date",
            "end_date",
            "notes",
        ]
        widgets = {
            "score": forms.NumberInput(
                attrs={"min": 0, "max": 10, "step": 0.1, "placeholder": "0-10"},
            ),
            "progress": forms.NumberInput(attrs={"min": 0}),
            "start_date": forms.DateTimeInput(attrs={"type": "datetime-local"})
            if settings.TRACK_TIME
            else forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateTimeInput(attrs={"type": "datetime-local"})
            if settings.TRACK_TIME
            else forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(
                attrs={"placeholder": "Add any notes or comments...", "rows": "5"},
            ),
        }


class MangaForm(MediaForm):
    """Form for manga."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Manga
        labels = {
            "progress": (
                f"Progress "
                f"({media_type_config.get_unit(MediaTypes.MANGA.value, short=False)}s)"
            ),
        }


class AnimeForm(MediaForm):
    """Form for anime."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Anime


class MovieForm(MediaForm):
    """Form for movies."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Movie
        fields = [
            "score",
            "status",
            "start_date",
            "end_date",
            "notes",
        ]


class GameForm(MediaForm):
    """Form for games."""

    backdrop_sources = (Sources.IGDB.value, Sources.MANUAL.value)
    progress = CustomDurationField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "hh:mm"}),
        label="Progress (Time Played)",
    )

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Game


class BookForm(MediaForm):
    """Form for books."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Book
        labels = {
            "progress": (
                f"Progress "
                f"({media_type_config.get_unit(MediaTypes.BOOK.value, short=False)}s)"
            ),
        }


class ComicForm(MediaForm):
    """Form for comics."""

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Comic
        labels = {
            "progress": (
                f"Progress "
                f"({media_type_config.get_unit(MediaTypes.COMIC.value, short=False)}s)"
            ),
        }


class PosterMediaForm(MediaForm):
    """Tracking form with a protected personal poster or channel logo."""

    poster_sources = (Sources.TMDB.value, Sources.MANUAL.value)
    poster_label = "Season poster URL"
    poster_help_text = "Your poster is kept when metadata is synced. Leave empty to use the original poster."
    poster_preview_label = "Poster preview"
    poster_restore_label = "Restore original poster"

    poster_url = forms.URLField(
        label="Season poster URL", required=False,
        help_text="Your poster is kept when metadata is synced. Leave empty to use the original poster.",
        widget=forms.URLInput(attrs={"x-model": "poster", "placeholder": "https://..."}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        source = self.instance.item.source if self.instance.item_id else self.initial.get("source")
        if source not in self.poster_sources:
            self.fields.pop("poster_url")
        else:
            self.fields["poster_url"].label = self.poster_label
            self.fields["poster_url"].help_text = self.poster_help_text

    def clean_poster_url(self):
        value = self.cleaned_data["poster_url"]
        if value and not value.lower().startswith(("http://", "https://")):
            raise forms.ValidationError("Use an HTTP or HTTPS image URL.")
        return value


class TvForm(PosterMediaForm):
    """Form for TV shows."""

    poster_label = "Series poster URL"
    backdrop_sources = (Sources.MANUAL.value,)

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = TV
        fields = ["score", "status", "notes"]


class SeasonForm(PosterMediaForm):
    """Form for seasons."""

    season_number = forms.IntegerField(widget=forms.HiddenInput(), required=False, min_value=0, max_value=9999)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "tmdb_id" not in self.fields or (
            self.is_bound and self.add_prefix("broadcast_time") not in self.data
        ):
            self.fields.pop("broadcast_time")

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = Season
        fields = [
            "score",
            "status",
            "notes",
            "broadcast_time",
        ]
        widgets = {
            **MediaForm.Meta.widgets,
            "broadcast_time": forms.TimeInput(format="%H:%M:%S", attrs={"type": "time", "step": "1"}),
        }
        labels = {"broadcast_time": "Broadcast time"}
        help_texts = {"broadcast_time": "Optional local time used to decide when episodes become available on Home."}

    def save(self, commit=True):
        """Save season with intelligent status assignment."""
        season = super().save(commit=False)
        
        # If this is a new season (no pk yet) and status is PLANNING,
        # check if parent TV series is completed
        if not season.pk and season.status == Status.PLANNING.value:
            try:
                # Try to find existing TV instance for this series
                tv_instance = TV.objects.get(
                    item__media_id=season.item.media_id,
                    item__source=season.item.source,
                    item__media_type=MediaTypes.TV.value,
                    user=season.user,
                )
                
                # If TV series is completed, set new season to IN_PROGRESS
                if tv_instance.status == Status.COMPLETED.value:
                    season.status = Status.IN_PROGRESS.value
                    
            except TV.DoesNotExist:
                # No TV instance exists yet, keep original status
                pass
        
        if commit:
            season.save()
        return season


class EpisodeForm(forms.Form):
    """Form for episodes - episodes don't have status, they're just created."""
    
    pass  # Episodes don't need additional fields beyond the base item creation


class EpisodeTrackingForm(forms.ModelForm):
    """Form for tracking episodes (marking as watched)."""

    class Meta:
        """Bind form to model."""

        model = Episode
        fields = ("end_date",)
        widgets = {
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        """Initialize the form."""
        super().__init__(*args, **kwargs)

        if settings.TRACK_TIME:
            self.fields["end_date"].widget = forms.DateTimeInput(
                attrs={"type": "datetime-local"},
            )
        else:
            self.fields["end_date"].widget = forms.DateInput(
                attrs={"type": "date"},
            )


class YoutubeForm(PosterMediaForm):
    """Form for YouTube channels."""

    poster_sources = (Sources.YOUTUBE.value,)
    backdrop_sources = (Sources.YOUTUBE.value, Sources.MANUAL.value)
    poster_label = "Channel logo URL"
    poster_help_text = "Your logo is kept when channel data is updated. Leave empty to use the original logo."
    poster_preview_label = "Channel logo preview"
    poster_restore_label = "Restore original logo"

    class Meta(MediaForm.Meta):
        """Bind form to model."""

        model = TV
        fields = ["score", "status", "notes"]
