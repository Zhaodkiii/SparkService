"""按成员绑定判断业务资源与附件是否对当前用户可见。"""

from __future__ import annotations


from django.apps import apps
from django.conf import settings
from django.utils.module_loading import import_string
from .scope import travel_owner


def _parse_business_id(business_id) -> int | None:
    if business_id is None:
        return None
    text = str(business_id).strip()
    if not text:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def member_id_for_business(business_type: str, business_id) -> int | None:
    """由 business_type + business_id 解析所属 member_id。"""
    bid = _parse_business_id(business_id)
    if bid is None:
        return None

    label = settings.FILE_MEMBER_MODELS.get((business_type or "").strip())
    model = apps.get_model(label) if label else None
    if model is None:
        return None
    return (
        model.objects.filter(id=bid, is_deleted=False)
        .values_list("member_id", flat=True)
        .first()
    )


def user_can_access_business(user, business_type: str, business_id) -> bool:
    if travel_owner(user):
        from .models import ManagedFileBusinessRelation
        return ManagedFileBusinessRelation.objects.filter(
            user=user, file__user=user, file__is_deleted=False, business_type=business_type,
            business_id=str(business_id or ""),
        ).exists()

    member_id = member_id_for_business(business_type, business_id)
    if member_id is None:
        return False
    return import_string(settings.FILE_MEMBER_BINDING)(user=user, member_id=member_id) is not None


def user_can_access_file(user, file_record) -> bool:
    if file_record is None or getattr(file_record, "is_deleted", False):
        return False
    if file_record.user_id == user.id:
        return True
    if travel_owner(user) or travel_owner(file_record.user):
        return False
    relations = file_record.business_relations.all()
    if hasattr(file_record, "_prefetched_objects_cache") and "business_relations" in getattr(
        file_record, "_prefetched_objects_cache", {}
    ):
        relations = file_record._prefetched_objects_cache["business_relations"]
    for relation in relations:
        if user_can_access_business(user, relation.business_type, relation.business_id):
            return True
    return False


def filter_accessible_relation_specs(user, relation_specs):
    """仅保留当前用户可访问的业务 ID（用于 ETag fingerprint）。"""
    filtered = []
    for business_type, business_ids in relation_specs:
        allowed = [
            str(item)
            for item in business_ids
            if item is not None and user_can_access_business(user, business_type, item)
        ]
        if allowed:
            filtered.append((business_type, allowed))
    return filtered
