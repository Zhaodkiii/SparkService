"""Template relation shared by book-link and library operations."""
from .models import MaterialLibrary


def template_records():
    return MaterialLibrary.template.field.related_model.objects.all()
