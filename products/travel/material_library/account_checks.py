from .models import UserSticker


def deactivate(*, user, now):
    return {"personal.stickers": UserSticker.objects.filter(owner=user).delete()[0]}
