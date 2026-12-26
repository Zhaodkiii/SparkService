from .models import TrialApplication


def deactivate(*, user, now):
    return {
        "ai_config.TrialApplication": TrialApplication.objects.filter(
            user=user
        ).delete()[0]
    }
