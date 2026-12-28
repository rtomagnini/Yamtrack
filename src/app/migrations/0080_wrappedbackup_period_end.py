from django.db import migrations, models


def preserve_original_cutoffs(apps, schema_editor):
    backup = apps.get_model("app", "WrappedBackup")
    recap = apps.get_model("app", "AnnualWrapped")
    # Earlier releases never changed an edition's cutoff during a rebuild.
    original = recap.objects.filter(pk=models.OuterRef("recap_id")).values("period_end")
    backup.objects.using(schema_editor.connection.alias).update(period_end=models.Subquery(original))


class Migration(migrations.Migration):
    dependencies = [("app", "0079_wrapped_publication")]

    operations = [
        migrations.AddField(
            model_name="wrappedbackup", name="period_end", field=models.DateField(null=True),
        ),
        migrations.RunPython(preserve_original_cutoffs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="wrappedbackup", name="period_end", field=models.DateField(),
        ),
    ]
