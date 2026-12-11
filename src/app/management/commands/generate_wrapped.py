from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from app.wrapped import generate_wrapped


class Command(BaseCommand):
    """Create or refresh a recap for a single user."""

    help = "Generate a private annual Wrapped for one user."

    def add_arguments(self, parser):
        """Accept a target year, user and optional preview mode."""
        parser.add_argument("year", type=int)
        parser.add_argument("--user-id", type=int, required=True)
        parser.add_argument("--preview", action="store_true")

    def handle(self, *_args, **options):
        """Generate the requested snapshot and report its state."""
        user = (
            get_user_model()
            .objects.filter(
                pk=options["user_id"],
                is_active=True,
                is_demo=False,
            )
            .first()
        )
        if user is None:
            raise CommandError("Active user not found.")
        try:
            recap = generate_wrapped(user, options["year"], preview=options["preview"])
        except ValueError as error:
            raise CommandError(str(error)) from error
        state = "preview" if recap.is_preview else "published"
        self.stdout.write(self.style.SUCCESS(f"Wrapped {recap.year} ({state}) saved."))
