from django.apps import AppConfig


class KnowledgeConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'knowledge'
    verbose_name = 'Knowledge index'

    def ready(self):
        # Importing the package registers every source adapter.
        from . import sources  # noqa: F401
