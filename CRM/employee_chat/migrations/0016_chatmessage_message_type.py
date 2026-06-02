from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employee_chat", "0015_chatroom_icon"),
    ]

    operations = [
        migrations.AddField(
            model_name="chatmessage",
            name="message_type",
            field=models.CharField(default="text", max_length=20),
        ),
    ]
