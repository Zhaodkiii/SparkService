from django.http import Http404
from .models import Version


def visible_version(user, pk, number):
    version = (
        Version.objects.select_related("template__series")
        .defer("snapshot")
        .filter(template_id=pk, number=number)
        .first()
    )
    authorize(user, version)
    return version


def authorize(user, version):
    if not version or not version.template.active:
        raise Http404()
    t = version.template
    if t.audience == "public":
        if not t.series.active:
            raise Http404()
    else:
        if not delivered_versions(user).filter(pk=version.pk).exists():
            raise Http404()


def delivered_versions(user):
    """Shared by downloads, import statistics and private pricing eligibility."""
    return Version.objects.filter(
        template__audience="private",
        template__owner=user,
        template__deleted_at__isnull=True,
        custom_delivery__status="delivered",
        custom_delivery__request__owner=user,
        custom_delivery__request__deleted_at__isnull=True,
    )
