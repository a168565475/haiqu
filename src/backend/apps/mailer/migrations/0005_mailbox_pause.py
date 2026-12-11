from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("mailer", "0004_mailbox_signature")]

    operations = [
        migrations.AddField(model_name="mailbox", name="paused_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="mailbox", name="pause_reason", field=models.CharField(blank=True, max_length=300)),
    ]
