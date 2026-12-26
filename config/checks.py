"""Validate late-bound services without invoking them or connecting to providers."""

from django.apps import apps
from django.conf import settings
from django.core.checks import Error, register
from django.utils.module_loading import import_string


@register()
def integration_check(app_configs=None, **kwargs):
    errors = []

    def invalid(key, reason):
        errors.append(Error(f"{key} 配置不可用，{reason}", id="spark.E001"))

    def verify(setting, path, methods=()):
        try:
            if not isinstance(path, str):
                raise TypeError("必须是导入路径")
            obj = import_string(path)
            if not callable(obj):
                raise TypeError("对象不可调用")
            for method in methods:
                if not callable(getattr(obj, method)):
                    raise TypeError(f"{method} 不可调用")
        except (ImportError, AttributeError, TypeError, ValueError) as exc:
            errors.append(Error(f"{setting} 配置不可用，{exc}", id="spark.E001"))

    for key in (
        "HEALTH_TOOL_PREVIEW",
        "ADMIN_SCOPE_RESOLVER",
        "TEMPLATE_SYNC_STATUS",
        "MEMBERSHIP_PRODUCTION_BENEFIT",
        "ADMIN_PERMISSION_CHECK",
        "ADMIN_AUDIT_WRITER",
        "FILE_MEMBER_BINDING",
    ):
        verify(key, getattr(settings, key, ""))
    verify(
        "HEALTH_MEMBERSHIP_SERVICE",
        settings.HEALTH_MEMBERSHIP_SERVICE,
        ("is_pro_user", "prepare_login", "tombstone_user"),
    )
    verify(
        "ACCOUNT_NOTIFICATION_SERVICE",
        settings.ACCOUNT_NOTIFICATION_SERVICE,
        (
            "normalize_scene_key",
            "send_phone_otp",
            "send_email_otp",
            "send_account_banned_sms",
        ),
    )
    for key, methods in (
        (
            "HEALTH_NUTRITION_GOALS",
            ("get_active_goal", "build_member_nutrition_goal_state_payload"),
        ),
        ("HEALTH_FOLLOW_UP", ("create_follow_up_tasks", "for_member")),
    ):
        for method in methods:
            verify(key, f"{getattr(settings, key, '')}.{method}")
    for key in (
        "TRAVEL_DEACTIVATION_HANDLERS",
        "TRAVEL_DEACTIVATION_CHECKS",
        "SHARED_DEACTIVATION_HANDLERS",
        "HEALTH_DEACTIVATION_HANDLERS",
        "DEACTIVATION_INDEX_APPS",
    ):
        paths = getattr(settings, key, None)
        if (
            not isinstance(paths, (list, tuple))
            or not paths
            or not all(isinstance(x, str) for x in paths)
        ):
            invalid(key, "必须提供非空路径列表")
            continue
        if len(paths) != len(set(paths)):
            invalid(key, "存在重复注册")
        for path in paths:
            if key != "DEACTIVATION_INDEX_APPS":
                verify(key, path)
                continue
            try:
                apps.get_app_config(path)
            except LookupError as exc:
                invalid(key, exc)

    def mapping(key):
        value = getattr(settings, key, None)
        if not isinstance(value, dict):
            invalid(key, "必须提供映射")
            return {}
        return value

    dispatchers = mapping("NOTIFICATION_DISPATCHERS")
    for topic in {
        "notification.support.dispatch",
        "notification.diary_customization.dispatch",
    } | dispatchers.keys():
        verify(topic, dispatchers.get(topic), ("delay",))
    labels = {
        **mapping("FILE_MEMBER_MODELS"),
        "ADMIN_AUDIT_MODEL": settings.ADMIN_AUDIT_MODEL,
    }
    for key, label in labels.items():
        try:
            apps.get_model(label)
        except (LookupError, ValueError, AttributeError, TypeError) as exc:
            invalid(key, exc)
    providers = mapping("BILLING_CONTENT_PROVIDERS")
    for kind, extra in (
        ("template", ("private_delivery",)),
        ("font", ("publication_issues", "access")),
        ("sticker_library", ()),
    ):
        verify(
            f"BILLING_CONTENT_PROVIDERS[{kind}]",
            providers.get(kind, ""),
            ("model", "available", "cover", *extra),
        )
    return errors


def model_dependencies():
    """Count declared fields only. A reverse Django descriptor is not another FK."""
    from collections import Counter
    from .products import APP_DIRECTORIES

    edges = Counter()
    for model in apps.get_models():
        source = model._meta.app_label
        if source not in APP_DIRECTORIES:
            continue
        for field in (*model._meta.local_fields, *model._meta.local_many_to_many):
            related = field.related_model
            if related is None or isinstance(related, str):
                continue
            target = related._meta.app_label
            if target != source and target in APP_DIRECTORIES:
                edges[source, target] += 1
    return edges


@register()
def model_boundary_check(app_configs=None, **kwargs):
    from graphlib import CycleError, TopologicalSorter
    from .products import HEALTH_LABELS, TRAVEL_LABELS, SHARED_LABELS

    errors = []
    graph = TopologicalSorter()
    for source, target in model_dependencies():
        graph.add(target, source)
        if (
            (source in HEALTH_LABELS and target in TRAVEL_LABELS)
            or (source in TRAVEL_LABELS and target in HEALTH_LABELS)
            or (
                source in SHARED_LABELS - {"backoffice"}
                and target in HEALTH_LABELS | TRAVEL_LABELS
            )
        ):
            errors.append(
                Error(f"跨产品模型依赖 {source} -> {target}", id="spark.E002")
            )
    try:
        graph.prepare()
    except CycleError as exc:
        errors.append(
            Error("模型依赖循环 " + " -> ".join(exc.args[1]), id="spark.E003")
        )
    return errors


@register()
def signal_check(app_configs=None, **kwargs):
    errors = []
    for path in (
        "accounts.events.device_verified",
        "accounts.events.session_invalidated",
        "billing.events.membership_processed",
        "infrastructure.messaging.sync_worker.source_finished",
    ):
        try:
            if import_string(path).has_listeners():
                continue
        except (ImportError, AttributeError):
            pass
        errors.append(Error(f"业务信号未注册监听器 {path}", id="spark.E004"))
    return errors
