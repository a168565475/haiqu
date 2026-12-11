from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("mailer", "0003_inbound_processing")]

    operations = [
        migrations.RenameField(model_name="mailbox", old_name="signature_html", new_name="signature"),
        migrations.AlterField(model_name="mailbox", name="signature", field=models.TextField(blank=True)),
    ]
