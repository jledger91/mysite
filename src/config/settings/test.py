import tempfile

from .base import *  # noqa: F401

SECRET_KEY = "test"
MEDIA_ROOT = tempfile.gettempdir()

DEBUG = True
ALLOWED_HOSTS = ["*"]
CELERY_TASK_ALWAYS_EAGER = True

# Avoids loading PyTorch and downloading a model in tests.
RECOMMENDATIONS_EMBEDDER = "recommendations.tests.fakes.BagOfWordsEmbedder"
