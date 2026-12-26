"""Merge narrow sorted streams while counting the complete member history."""

from datetime import date, datetime, time
from heapq import merge
from itertools import islice

from django.db.models import DateField, F
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from medical.models import (
    MedicalCase,
    HealthExamReport,
    ExaminationReport,
    MedicationPlan,
    Visit,
)


def _events(query, kind, labels, fallback, stop):
    rows = query.order_by("-event_at", "-pk").values_list("event_at", "pk", *labels)[
        :stop
    ]
    for when, pk, *values in rows.iterator(chunk_size=100):
        yield {
            "date": when,
            "type": kind,
            "resource_id": pk,
            "title": next((value for value in values if value), fallback),
        }


def _timestamp(item):
    when = item["date"]
    if isinstance(when, date) and not isinstance(when, datetime):
        return timezone.make_aware(datetime.combine(when, time.min))
    return when


def timeline_page(member_id, page, page_size):
    sources = (
        (
            MedicalCase,
            F("updated_at"),
            "medical_case",
            ("title", "diagnosis_summary"),
            "病例",
        ),
        (
            HealthExamReport,
            Coalesce("exam_date", Cast("updated_at", DateField())),
            "health_exam_report",
            ("institution_name",),
            "体检报告",
        ),
        (
            ExaminationReport,
            Coalesce("performed_at", "updated_at"),
            "examination_report",
            ("item_name",),
            "检查报告",
        ),
        (
            MedicationPlan,
            F("start_date"),
            "medication_plan",
            ("drug_name",),
            "用药计划",
        ),
        (
            Visit,
            Coalesce("visited_at", "updated_at"),
            "visit",
            ("department",),
            "就诊记录",
        ),
    )
    streams = []
    total = 0
    stop = page * page_size
    for model, event_at, kind, labels, fallback in sources:
        query = model.objects.filter(member_id=member_id, is_deleted=False)
        count = query.count()
        total += count
        if count:
            streams.append(
                _events(query.annotate(event_at=event_at), kind, labels, fallback, stop)
            )
    ordered = merge(*streams, key=_timestamp, reverse=True)
    return list(islice(ordered, stop - page_size, stop)), total
