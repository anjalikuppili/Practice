from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employee_chat", "0010_chatmessage_delivered_at_chatmessage_is_delivered_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="chatmessage",
            name="is_forwarded",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="chatmessage",
            name="reply_to",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.SET_NULL,
                related_name="replies",
                to="employee_chat.chatmessage",
            ),
        ),
    ]
