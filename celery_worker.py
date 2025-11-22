"""
Celery worker entry point.
Run this file to start the Celery worker:
    celery -A celery_worker.celery worker --loglevel=info
"""

import os
import warnings
from app import celery

# Suppress the root user warning for containerized environments (Railway, Docker, etc.)
# In containerized environments, running as root is common and acceptable
# Filter warnings from celery.platforms module about running as root
warnings.filterwarnings("ignore", message=".*superuser privileges.*")
warnings.filterwarnings("ignore", message=".*running the worker with superuser.*")
warnings.filterwarnings("ignore", message=".*You're running the worker with superuser.*")
warnings.filterwarnings("ignore", category=UserWarning, module="celery.platforms")

if __name__ == "__main__":
    celery.start()
