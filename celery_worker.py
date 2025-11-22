"""
Celery worker entry point.
Run this file to start the Celery worker:
    celery -A celery_worker.celery worker --loglevel=info
"""

from app import celery

if __name__ == "__main__":
    celery.start()
