"""Synchronous login hooks run before entitlement projection; invalidation runs on commit."""
from django.dispatch import Signal

device_verified = Signal()
session_invalidated = Signal()
