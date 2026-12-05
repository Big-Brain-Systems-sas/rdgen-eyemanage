# EyeManage: per-build token, zip name and creation time for the open runner endpoints.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rdgenerator', '0002_githubrun_github_run_id'),
    ]

    operations = [
        migrations.AddField(
            model_name='githubrun',
            name='token_hash',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='githubrun',
            name='zip_file',
            field=models.CharField(blank=True, default='', max_length=100),
        ),
        migrations.AddField(
            model_name='githubrun',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, null=True),
        ),
    ]
