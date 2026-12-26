"""Discover all source roots while loading each model under one app label."""

from django.test.runner import DiscoverRunner
from .products import SOURCE_ROOTS


class ProjectRunner(DiscoverRunner):
    def build_suite(self, test_labels=None, **kwargs):
        return super().build_suite(test_labels or [".", *SOURCE_ROOTS], **kwargs)
