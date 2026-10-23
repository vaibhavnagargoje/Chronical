import logging
import os
import sys
import threading

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class AssistantConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'assistant'
    verbose_name = 'Ask IndianDistricts'

    def ready(self):
        # Loading the embedding model takes ~20 s: do it in the background when the
        # dev server starts, so the first question does not wait for it.
        serving = 'runserver' in sys.argv and (os.environ.get('RUN_MAIN') == 'true' or '--noreload' in sys.argv)
        if serving and settings.ASSISTANT['ENABLED']:
            threading.Thread(target=_warm_up, name='assistant-warm-up', daemon=True).start()


def _warm_up():
    try:
        from knowledge.embedding import get_embedder

        get_embedder()
        logger.info('Ask IndianDistricts: embedding model loaded')
    except Exception:
        logger.exception('Ask IndianDistricts: could not preload the embedding model')
