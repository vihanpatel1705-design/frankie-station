from django.apps import AppConfig


class PosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'pos'
    verbose_name = 'Frankie Station POS'

    def ready(self):
        from .cloud_sync import start_cloud_watcher_if_enabled

        start_cloud_watcher_if_enabled()
