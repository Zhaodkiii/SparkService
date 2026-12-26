"""Shared validation for admin list, search and log queries."""

from datetime import date, datetime, time, timedelta

from django.utils import timezone
from rest_framework.exceptions import ValidationError


def positive_int(request, key, default):
    raw = str(request.query_params.get(key, default)).strip()
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 18 or int(raw) < 1:
        raise ValidationError({key: "请输入正整数"})
    return int(raw)


def pagination(request, default_page_size=20, maximum=100):
    return positive_int(request, "page", 1), min(
        positive_int(request, "page_size", default_page_size), maximum
    )


def query_date(value, key):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value or not 1000 <= result.year < 9999:
            raise ValueError
        return result
    except ValueError:
        raise ValidationError({key: "请输入有效的 YYYY-MM-DD 日期"}) from None


def created_between(queryset, request):
    """Use local midnight bounds so the DB can use the created_at index."""

    def boundary(key):
        value = (request.query_params.get(key) or "").strip()
        return query_date(value, key) if value else None

    start, end = boundary("date_from"), boundary("date_to")
    if start and end and start > end:
        raise ValidationError({"date_to": "结束日期不能早于开始日期"})
    if start:
        queryset = queryset.filter(
            created_at__gte=timezone.make_aware(datetime.combine(start, time.min))
        )
    if end:
        queryset = queryset.filter(
            created_at__lt=timezone.make_aware(
                datetime.combine(end + timedelta(days=1), time.min)
            )
        )
    return queryset
