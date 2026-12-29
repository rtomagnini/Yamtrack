"""Preview the episode metadata available for manual series imports."""

import json
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder

from integrations.plex_library import PlexError, PlexLibraryClient


class Command(BaseCommand):
    """Read an episode without saving anything or revealing file paths."""

    help = "Inspect one Plex episode by ratingKey without importing it."

    def add_arguments(self, parser):
        """Accept a Plex episode key, not an external series ID."""
        parser.add_argument("rating_key")

    def handle(self, *_args, **options):
        """Print the normalized episode as JSON."""
        try:
            episode = PlexLibraryClient().episode(options["rating_key"])
        except PlexError as exc:
            raise CommandError(str(exc)) from None
        data = asdict(episode)
        data["file_count"] = len(data.pop("files"))
        data["runtime_minutes"] = episode.runtime
        self.stdout.write(
            json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2),
        )
