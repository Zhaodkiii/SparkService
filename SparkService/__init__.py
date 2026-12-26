"""Compatibility entry point for WSGI, ASGI and celery -A SparkService."""
import config as config

from .celery import app as celery_app

__all__ = ("celery_app",)
