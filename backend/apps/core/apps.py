from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        from .realtime import install_signals
        install_signals()
        from .local_admin import install_labels
        install_labels()
        from . import monitoring  # noqa: F401
