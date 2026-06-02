# Generated migration to add missing leave_name field

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('add_employee', '0029_employee_experience_level'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='leave_name',
            field=models.CharField(blank=True, max_length=100, null=True),
        ),
    ]
