# Generated migration for chunks_count and is_processing fields

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ragchatbot', '0002_add_groq_and_hf'),
    ]

    operations = [
        # Add chunks_count field
        migrations.AddField(
            model_name='knowledgefile',
            name='chunks_count',
            field=models.IntegerField(default=0),
        ),
        # Add is_processing field
        migrations.AddField(
            model_name='knowledgefile',
            name='is_processing',
            field=models.BooleanField(default=False),
        ),
    ]
