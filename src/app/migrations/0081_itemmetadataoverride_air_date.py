from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("app", "0080_wrappedbackup_period_end")]

    operations = [
        migrations.AddField(
            model_name="itemmetadataoverride", name="air_date", field=models.DateField(blank=True, null=True),
        ),
    ]
