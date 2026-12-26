"""Task projection for a confirmed medical exam plan."""

import logging
from datetime import timedelta
from typing import Any
from django.utils import timezone
from medical.models import Member, MemberMedicalExamPlan
from task_system.models import (
    Task,
    TaskMedical,
    TaskNotification,
    TaskNotificationStatus,
    TaskPriority,
    TaskSource,
    TaskStatus,
    TaskType,
)

logger = logging.getLogger(__name__)


def for_member(member_id):
    return Task.objects.filter(
        member_id=member_id, business_type="medical_exam_follow_up"
    ).order_by("-updated_at", "-id")


def _priority_value(priority: str) -> int:
    mapping = {
        "high": TaskPriority.HIGH,
        "medium": TaskPriority.MEDIUM,
        "low": TaskPriority.LOW,
    }
    return mapping.get((priority or "").lower(), TaskPriority.MEDIUM)


def create_follow_up_tasks(
    *,
    user,
    member: Member,
    plan: MemberMedicalExamPlan,
    follow_up_tasks: list[dict[str, Any]],
    selected_keys: list[str] | None,
) -> list[dict[str, Any]]:
    selected = set(selected_keys or [])
    created: list[dict[str, Any]] = []
    for draft in follow_up_tasks:
        key = str(draft.get("key") or "")
        if selected and key not in selected:
            continue
        due_days = int(draft.get("due_in_days") or 90)
        reminder_time = timezone.now() + timedelta(days=due_days)
        task = Task.objects.create(
            member=member,
            creator=user,
            title=str(draft.get("title") or "复查提醒"),
            description=str(draft.get("source_abnormal_name") or ""),
            type=TaskType.MEDICAL,
            status=TaskStatus.PENDING,
            priority=_priority_value(str(draft.get("priority") or "medium")),
            business_type="medical_exam_follow_up",
            business_id=str(plan.id),
            source=TaskSource.AI
            if plan.source.startswith("ai_")
            else TaskSource.REPORT,
            due_time=reminder_time,
        )
        TaskMedical.objects.create(
            task=task,
            status=TaskStatus.PENDING,
            reminder_time=reminder_time,
            medical_task_type=str(
                draft.get("medical_task_type") or "general_follow_up"
            ),
            description=str(draft.get("source_abnormal_name") or ""),
            source="ai_report"
            if plan.source == MemberMedicalExamPlan.Source.AI_REPORT
            else "ai_baseline",
            created_by=user,
            operator=user,
        )
        TaskNotification.objects.create(
            task=task,
            member=member,
            status=TaskNotificationStatus.PENDING,
            reminder_time=reminder_time,
            template_code="health_task_default",
            template_params={
                "title": "健康任务提醒",
                "content": f"你有一个待完成任务：{task.title}",
                "task_id": task.id,
            },
        )
        created.append(
            {
                "task_id": task.id,
                "key": key,
                "title": task.title,
                "reminder_time": reminder_time.isoformat(),
            }
        )
    logger.info(
        "exam-plan created follow-up tasks count=%s member_id=%s plan_id=%s",
        len(created),
        member.id,
        plan.id,
    )
    return created
