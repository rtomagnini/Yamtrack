from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("app", "0076_wrapped_backup")]
    operations = [
        migrations.AddField(
            model_name="annualwrapped",
            name="reading_position",
            field=models.CharField(blank=True, default="", max_length=80),
        ),
    ]
