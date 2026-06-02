from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employee_chat", "0011_chatmessage_is_forwarded_chatmessage_reply_to"),
    ]

    operations = [
        migrations.AddField(
            model_name="chatroommember",
            name="last_seen_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
