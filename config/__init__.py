"""Preserve existing Django app, migration and Celery names across source roots."""

from pathlib import Path
import sys

from .products import SOURCE_ROOTS

ROOT = Path(__file__).resolve().parent.parent
for source in reversed(SOURCE_ROOTS):
    directory = str(ROOT / source)
    if directory not in sys.path:
        sys.path.insert(1, directory)
