from django.dispatch import Signal

# Dispatch synchronously: receiver failures must reach the webhook retry policy.
membership_processed = Signal()
