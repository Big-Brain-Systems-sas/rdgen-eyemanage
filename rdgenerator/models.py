from django.db import models

class GithubRun(models.Model):
    id = models.IntegerField(verbose_name="ID",primary_key=True)
    uuid = models.CharField(verbose_name="uuid", max_length=100)
    status = models.CharField(verbose_name="status", max_length=100)
    github_run_id = models.BigIntegerField(null=True, blank=True)
    # EyeManage: the open runner endpoints (get_zip, cleanzip, save_custom_client) are
    # tied to one build. token_hash = sha256 of the per-build upload token the runner gets
    # inside the encrypted zip; zip_file = exact name of that zip in temp_zips/;
    # created_at bounds how long a build counts as running.
    token_hash = models.CharField(max_length=64, blank=True, default='')
    zip_file = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, null=True)
