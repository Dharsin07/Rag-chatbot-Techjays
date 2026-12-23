# Generated migration for Groq and Hugging Face integration

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ragchatbot', '0001_initial'),
    ]

    operations = [
        # Add Groq API key field
        migrations.AddField(
            model_name='llmsettings',
            name='groq_api_key_enc',
            field=models.TextField(blank=True, default=''),
        ),
        # Add embedding backend configuration fields
        migrations.AddField(
            model_name='llmsettings',
            name='embedding_backend',
            field=models.CharField(default='huggingface', max_length=32),
        ),
        migrations.AddField(
            model_name='llmsettings',
            name='embedding_model',
            field=models.CharField(blank=True, default='sentence-transformers/all-MiniLM-L6-v2', max_length=255),
        ),
        # Update default LLM provider to Groq
        migrations.AlterField(
            model_name='llmsettings',
            name='provider',
            field=models.CharField(default='groq', max_length=32),
        ),
        # Update default model to Mixtral
        migrations.AlterField(
            model_name='llmsettings',
            name='model',
            field=models.CharField(blank=True, default='mixtral-8x7b-32768', max_length=128),
        ),
    ]
