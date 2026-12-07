from .base import *  # noqa: F401

DEBUG = True
ALLOWED_HOSTS = ["*"]
CELERY_TASK_ALWAYS_EAGER = True

# Avoids loading PyTorch and downloading a model in tests.
RECOMMENDATIONS_EMBEDDER = "recommendations.tests.fakes.BagOfWordsEmbedder"
