from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("app", "0077_wrapped_position")]
    operations = [
        migrations.AddField(
            model_name="gamesession",
            name="platform",
            field=models.CharField(blank=True, default="", max_length=60),
        ),
    ]
