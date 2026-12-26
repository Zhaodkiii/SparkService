from django.conf import settings
from collections import defaultdict

from backoffice.models import AdminPermission, AdminRole, AdminUserRole


def get_user_role_codes(user_id: int) -> list[str]:
    return list(
        AdminUserRole.objects.filter(user_id=user_id, role__is_active=True)
        .select_related("role")
        .values_list("role__code", flat=True)
        .distinct()
    )


def get_user_permission_codes(user_id: int) -> list[str]:
    return list(
        AdminPermission.objects.filter(
            permission_roles__role__role_users__user_id=user_id,
            permission_roles__role__is_active=True,
            is_active=True,
        )
        .values_list("code", flat=True)
        .distinct()
    )


def effective_permission_codes(user):
    return set(get_user_permission_codes(user.pk)) | {
        code for code in user.get_all_permissions() if code.partition(".")[0] in settings.ADMIN_TRAVEL_LABELS
    }


def has_permission_code(user_id: int, code: str) -> bool:
    if not code or not user_id:
        return False
    if code.partition(".")[0] in settings.ADMIN_TRAVEL_LABELS:
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(pk=user_id,is_active=True,is_staff=True).first()
        if user and user.has_perm(code):
            return True
    return AdminPermission.objects.filter(
        code=code,
        is_active=True,
        permission_roles__role__role_users__user__is_staff=True,
        permission_roles__role__role_users__user__is_active=True,
        permission_roles__role__role_users__user_id=user_id,
        permission_roles__role__is_active=True,
    ).exists()


def get_user_menu_tree(user_id: int) -> list[dict]:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.filter(pk=user_id, is_active=True).only("is_superuser").first()
    if not user:
        return []
    menus = AdminPermission.objects.filter(
        permission_type=AdminPermission.PermissionType.MENU, is_active=True
    )
    # Imported Django superusers may not have an AdminUserRole. Reading their
    # menu catalog should not create a role binding or change API grants.
    if not user.is_superuser:
        menus = menus.filter(
            permission_roles__role__role_users__user_id=user_id,
            permission_roles__role__is_active=True,
        )
    menu_rows = menus.order_by("id").values("code", "name", "path", "parent_code").distinct()

    grouped = defaultdict(list)
    index = {}
    for row in menu_rows:
        node = {
            "code": row["code"],
            "name": row["name"],
            "path": row["path"],
            "children": [],
        }
        index[row["code"]] = node
        grouped[row["parent_code"]].append(node)

    for code, node in index.items():
        node["children"] = grouped.get(code, [])

    return grouped.get("", [])


def bootstrap_admin_permissions() -> None:
    role, new_role = AdminRole.objects.get_or_create(
        code="super_admin",
        defaults={"name": "Super Admin", "description": "Full access"},
    )

    defaults = [
        ("scope:health", "健康账号作用域", "api", "", ""),
        ("scope:travel", "旅行账号作用域", "api", "", ""),
        ("menu:dashboard", "仪表盘", "menu", "/dashboard", ""),
        ("menu:tasks", "异步任务", "menu", "/tasks", ""),
        ("menu:tasks:dashboard", "异步任务看板", "menu", "/tasks", "menu:tasks"),
        ("menu:tasks:manager", "异步任务管理", "menu", "/tasks/manager", "menu:tasks"),
        ("menu:users", "用户管理", "menu", "/users", ""),
        ("menu:users:list", "用户管理", "menu", "/users", "menu:users"),
        ("menu:users:devices", "设备管理", "menu", "/users/devices", "menu:users"),
        ("menu:users:deactivations", "注销管理", "menu", "/users/deactivations", "menu:users"),
        ("menu:users:blacklist", "黑名单管理", "menu", "/users/blacklist", "menu:users"),
        ("menu:notifications", "通知中心", "menu", "/notifications", ""),
        ("menu:notifications:overview", "总览", "menu", "/notifications/overview", "menu:notifications"),
        ("menu:notifications:users", "通知用户列表", "menu", "/notifications/users", "menu:notifications"),
        ("menu:notifications:templates", "通知模板", "menu", "/notifications/templates", "menu:notifications"),
        ("menu:notifications:campaigns", "发送活动", "menu", "/notifications/campaigns", "menu:notifications"),
        ("menu:notifications:records", "发送记录", "menu", "/notifications/records", "menu:notifications"),
        ("menu:notifications:records:all", "全渠道记录", "menu", "/notifications/records/all", "menu:notifications:records"),
        ("menu:notifications:records:apns", "APNs发送记录", "menu", "/notifications/apns", "menu:notifications:records"),
        ("menu:notifications:records:sms", "短信发送记录", "menu", "/notifications/sms", "menu:notifications:records"),
        ("menu:notifications:records:email", "邮箱发送记录", "menu", "/notifications/email", "menu:notifications:records"),
        ("menu:notifications:suppressions", "异常与抑制", "menu", "/notifications/suppressions", "menu:notifications"),
        ("menu:notifications:analytics", "统计分析", "menu", "/notifications/analytics", "menu:notifications"),
        ("menu:notifications:channel_settings", "渠道设置", "menu", "/notifications/channel-settings", "menu:notifications"),
        ("menu:version", "版本控制", "menu", "/version", ""),
        ("menu:version:configs", "版本配置", "menu", "/version/configs", "menu:version"),
        ("menu:version:logs", "检查日志", "menu", "/version/logs", "menu:version"),
        ("menu:ai", "AI 场景配置", "menu", "/ai-config", ""),
        ("menu:ai:scenario", "AI 场景配置", "menu", "/ai-config/scenarios", "menu:ai"),
        ("menu:ai:models", "模型目录", "menu", "/ai-config/models", "menu:ai"),
        ("menu:ai:small_tasks", "AI 小任务", "menu", "/ai-config/small-tasks", "menu:ai"),
        ("menu:ai:provider", "Provider 配置", "menu", "/ai-config/providers", "menu:ai"),
        ("menu:ai:trial", "试用期", "menu", "/ai-config/trials", "menu:ai"),
        ("menu:subscriptions", "订阅与权益", "menu", "/subscriptions", ""),
        ("menu:system:applications", "应用与凭证", "menu", "/system/applications", ""),
        ("menu:rbac", "权限管理", "menu", "/rbac", ""),
        ("menu:audit", "审计日志", "menu", "/audit", ""),
        ("menu:audit:operator", "操作员日志", "menu", "/audit/admin", "menu:audit"),
        ("menu:audit:system", "系统日志", "menu", "/audit/system", "menu:audit"),
        ("audit:operator:list", "查看操作员日志", "api", "/api/admin/v1/audit/logs/", ""),
        ("audit:system:list", "查看系统日志", "api", "/api/admin/v1/audit/system-logs/", ""),
        ("audit:system:detail", "查看系统日志详情", "api", "/api/admin/v1/audit/system-logs/detail/", ""),
        ("audit:system:raw", "查看系统日志原文", "api", "/api/admin/v1/audit/system-logs/detail/", ""),
        ("audit:system:login", "查看登录日志", "api", "/api/admin/v1/audit/login-logs/", ""),
        ("menu:conversations", "对话", "menu", "/conversations", ""),
        ("menu:conversations:users", "用户对话", "menu", "/conversations/users", "menu:conversations"),
        ("menu:medical_data", "医疗数据", "menu", "/medical-data", ""),
        ("menu:medical_data:users", "用户医疗数据", "menu", "/medical-data/users", "menu:medical_data"),
        ("menu:medical_data:quality", "数据质检", "menu", "/medical-data/quality", "menu:medical_data"),
        ("menu:medical_data:attachments", "附件与识别", "menu", "/medical-data/attachments", "menu:medical_data"),
        ("menu:medical_data:analytics", "医疗数据统计", "menu", "/medical-data/analytics", "menu:medical_data"),
        ("menu:articles", "文章模块", "menu", "/articles", ""),
        ("menu:articles:overview", "文章总览", "menu", "/articles/overview", "menu:articles"),
        ("menu:articles:list", "文章管理", "menu", "/articles/list", "menu:articles"),
        ("menu:articles:categories", "分类管理", "menu", "/articles/categories", "menu:articles"),
        ("menu:articles:tags", "标签管理", "menu", "/articles/tags", "menu:articles"),
        ("menu:articles:locales", "多语言管理", "menu", "/articles/locales", "menu:articles"),
        ("menu:articles:analytics", "阅读数据", "menu", "/articles/analytics", "menu:articles"),
        ("menu:articles:compliance", "来源合规", "menu", "/articles/compliance", "menu:articles"),
        ("menu:articles:recycle_bin", "回收站", "menu", "/articles/recycle-bin", "menu:articles"),
        ("content.article.read", "查看文章", "api", "", "menu:articles:list"),
        ("content.article.create", "创建文章", "button", "", "menu:articles:list"),
        ("content.article.update", "编辑文章", "button", "", "menu:articles:list"),
        ("content.article.delete", "删除文章", "button", "", "menu:articles:list"),
        ("content.article.publish", "发布文章", "button", "", "menu:articles:list"),
        ("content.article.offline", "下架文章", "button", "", "menu:articles:list"),
        ("content.article.archive", "归档文章", "button", "", "menu:articles:list"),
        ("content.version.read", "查看文章版本", "api", "", "menu:articles:list"),
        ("content.version.rollback", "回滚文章版本", "button", "", "menu:articles:list"),
        ("content.category.read", "查看文章分类", "api", "", "menu:articles:categories"),
        ("content.category.create", "创建文章分类", "button", "", "menu:articles:categories"),
        ("content.category.update", "编辑文章分类", "button", "", "menu:articles:categories"),
        ("content.category.delete", "删除文章分类", "button", "", "menu:articles:categories"),
        ("content.tag.read", "查看文章标签", "api", "", "menu:articles:tags"),
        ("content.tag.create", "创建文章标签", "button", "", "menu:articles:tags"),
        ("content.tag.update", "编辑文章标签", "button", "", "menu:articles:tags"),
        ("content.tag.delete", "删除文章标签", "button", "", "menu:articles:tags"),
        ("content.tag.merge", "合并文章标签", "button", "", "menu:articles:tags"),
        ("api:medical_data:user:list", "医疗数据用户列表", "api", "", "menu:medical_data:users"),
        ("api:medical_data:member:list", "医疗数据成员列表", "api", "", "menu:medical_data:users"),
        ("api:medical_data:member:complete", "成员医疗数据总览", "api", "", "menu:medical_data:users"),
        ("api:medical_data:resource:detail", "医疗资源详情", "api", "", "menu:medical_data:users"),
        ("button:medical_data:raw_json:view", "查看医疗原始 JSON", "button", "", "menu:medical_data:users"),
        ("button:medical_data:attachment:view", "预览医疗附件", "button", "", "menu:medical_data:users"),
        ("button:medical_data:attachment:download", "下载医疗附件", "button", "", "menu:medical_data:users"),
        ("button:medical_data:sensitive:view", "查看医疗未脱敏字段", "button", "", "menu:medical_data:users"),
        ("button:medical_data:export", "医疗数据导出", "button", "", "menu:medical_data:users"),
        ("button:user:status:update", "用户状态更新", "button", "", "menu:users"),
        ("button:user:pro:grant", "用户发放 Pro", "button", "", "menu:users"),
        ("button:user:pro:recycle", "用户回收 Pro", "button", "", "menu:users"),
        ("button:user:device:revoke", "设备吊销更新", "button", "", "menu:users:devices"),
        ("button:user:deactivation:cancel", "注销单取消", "button", "", "menu:users:deactivations"),
        ("button:user:deactivation:retry", "注销单重试", "button", "", "menu:users:deactivations"),
        ("button:user:blacklist:manage", "黑名单管理", "button", "", "menu:users:blacklist"),
        ("button:tasks:manager:control", "异步任务启停", "button", "", "menu:tasks:manager"),
        ("button:notification:send", "发送通知", "button", "", "menu:notifications:users"),
        ("button:notification:template:edit", "编辑模板", "button", "", "menu:notifications:templates"),
        ("button:notification:sms:query_send_details", "查询短信回执", "button", "", "menu:notifications:records:sms"),
        ("button:version:config:create", "版本配置新增", "button", "", "menu:version:configs"),
        ("button:version:config:update", "版本配置更新", "button", "", "menu:version:configs"),
        ("button:ai:scenario:create", "AI场景新增", "button", "", "menu:ai:scenario"),
        ("button:ai:scenario:update", "AI场景更新", "button", "", "menu:ai"),
        ("button:ai:model:create", "模型目录新增", "button", "", "menu:ai:models"),
        ("button:ai:model:update", "模型目录更新", "button", "", "menu:ai:models"),
        ("button:ai:small_task:create", "AI小任务新增", "button", "", "menu:ai:small_tasks"),
        ("button:ai:small_task:update", "AI小任务更新", "button", "", "menu:ai:small_tasks"),
        ("button:ai:provider:create", "AI供应商新增", "button", "", "menu:ai:provider"),
        ("button:ai:provider:update", "AI供应商更新", "button", "", "menu:ai"),
        ("button:ai:trial:approve", "试用通过", "button", "", "menu:ai:trial"),
        ("button:ai:trial:reject", "试用拒绝", "button", "", "menu:ai:trial"),
        ("button:ai:trial:recycle", "试用回收权限", "button", "", "menu:ai:trial"),
        ("button:ai:trial:grant", "试用发放权限", "button", "", "menu:ai:trial"),
        ("button:subscription:event:replay", "重放订阅 Webhook", "button", "", "menu:subscriptions"),
        ("button:subscription:user:sync", "重新同步订阅权益", "button", "", "menu:subscriptions"),
        ("button:rbac:role:assign", "角色分配", "button", "", "menu:rbac"),
        ("menu:conversations:quick_questions", "快捷问题配置", "menu", "/conversations/quick-questions", "menu:conversations"),
        ("conversation.quick_question.config.read", "查看快捷问题配置", "api", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.config.create", "新增快捷问题", "button", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.config.update", "编辑快捷问题", "button", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.config.enable", "启用快捷问题", "button", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.config.disable", "停用快捷问题", "button", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.generated.read", "查看生成记录", "api", "", "menu:conversations:quick_questions"),
        ("conversation.quick_question.click.read", "查看点击记录", "api", "", "menu:conversations:quick_questions"),
        ("menu:ai:runtime", "AI 服务配置", "menu", "/ai-config/runtime", "menu:ai"),
        ("button:ai:runtime:edit", "编辑 AI 配置", "button", "", "menu:ai:runtime"),
        ("button:ai:runtime:credential", "维护 AI 凭证", "button", "", "menu:ai:runtime"),
        ("button:ai:runtime:test", "测试 AI 配置", "button", "", "menu:ai:runtime"),
        ("button:ai:runtime:publish", "发布 AI 配置", "button", "", "menu:ai:runtime"),
        ("button:ai:runtime:control", "停用 AI 服务", "button", "", "menu:ai:runtime"),
        ("button:ai:runtime:audit", "查看 AI 配置审计", "button", "", "menu:ai:runtime"),
        ("diary_presets.sync_template", "整本模板同步生产", "button", "", "menu:content:templates"),
        ("font_library.sync_fontfamily", "字体同步生产", "button", "", "menu:content:fonts"),
        ("font_library.view_fontfamily", "查看字体", "button", "", "menu:content:fonts"),
        ("font_library.change_fontfamily", "编辑字体", "button", "", "menu:content:fonts"),
        ("font_library.upload_fontfamily", "上传字体", "button", "", "menu:content:fonts"),
        ("font_library.publish_fontfamily", "发布字体", "button", "", "menu:content:fonts"),
        ("font_library.takedown_fontfamily", "上下架字体", "button", "", "menu:content:fonts"),
        ("menu:content", "内容资源", "menu", "/content", ""),
        # Sidebar entries only. Each view still enforces its own API permissions.
        ("menu:content:sync", "批量同步到生产", "menu", "/content/sync", "menu:content"),
        ("menu:customizations", "专属定制", "menu", "/diary-customizations", ""),
        ("menu:customization-packages", "数字定制套餐", "menu", "/diary-customizations/packages", ""),
        ("menu:billing", "内容定价与使用权益", "menu", "/billing", ""),
        ("menu:billing:transactions", "交易中心", "menu", "/billing/transactions", ""),
        ("menu:print-orders", "印制订单", "menu", "/print-orders", ""),
        ("menu:print-payments", "支付管理", "menu", "/print-payments", ""),
        ("menu:print-coupons", "印制优惠券", "menu", "/print-coupons", ""),
        ("menu:print-campaigns", "实体书优惠活动", "menu", "/print-campaigns", ""),
        ("menu:support:tickets", "反馈工单", "menu", "/support/tickets", ""),
        ("menu:support:content", "帮助内容", "menu", "/support/content", ""),
        ("menu:support:config", "反馈服务配置", "menu", "/support/config", ""),
        ("menu:content:templates", "模板管理", "menu", "/content/templates", "menu:content"),
        ("menu:content:stickers", "贴纸管理", "menu", "/content/stickers", "menu:content"),
        ("menu:content:backgrounds", "背景管理", "menu", "/content/backgrounds", "menu:content"),
        ("menu:content:fonts", "字体管理", "menu", "/content/fonts", "menu:content"),
        ("menu:ai:production", "AI 制作额度", "menu", "/ai-config/production", "menu:ai"),
        ("button:ai:production:publish", "发布制作策略", "button", "", "menu:ai:production"),
        ("button:ai:production:reset", "重置用户制作额度", "button", "", "menu:ai:production"),
        ("button:ai:production:adjust", "纠正模型用量", "button", "", "menu:ai:production"),
        ("button:ai:production:control", "制作服务维护", "button", "", "menu:ai:production"),
        ("menu:invitations", "分享邀请与奖励", "menu", "/growth/invitations", ""),
        ("public_experience.view_invitationcampaign", "查看邀请与奖励", "api", "/api/admin/v1/experience/invitations/", "menu:invitations"),
        ("public_experience.change_invitationcampaign", "配置邀请活动", "button", "", "menu:invitations"),
        ("public_experience.add_invitationreward", "发放邀请奖励", "button", "", "menu:invitations"),
        ("ai_production.change_productionresetcard", "撤销未使用重置卡", "button", "", "menu:invitations"),
    ]
    defaults += [(f'support_center.{code}', name, 'api', '', '') for code,name in [('view_ticket','查看反馈工单'),('view_all_tickets','查看全部反馈'),('reply_ticket','回复反馈'),('assign_ticket','分派反馈'),('close_ticket','关闭反馈'),('reopen_ticket','重开反馈'),('view_contact','查看反馈联系方式'),('redact_content','隐藏反馈内容'),('edit_help','编辑帮助'),('publish_help','发布帮助'),('manage_config','配置反馈服务')]]

    from backoffice.models import AdminPermission, AdminRolePermission

    # Register assignable operations without changing any existing role grants.
    business_codes = {
        "billing": {"view_pricing":"查看定价", "change_pricing_draft":"修改定价草稿", "publish_pricing":"发布定价", "view_transactions":"查看交易", "resolve_refund":"处理退款"},
        "diary_presets": {"change_template":"管理模板和定制"},
        "material_library": {f"{action}_materiallibrary":label+"素材库" for action,label in (("view","查看"),("change","编辑"),("publish","发布"),("takedown","下架"),("delete","删除"),("sync","同步"))},
        "print_orders": {
            "change_order":"管理印制订单", "download_order":"下载生产文件", "refund_order":"印制退款",
            "view_paymentattempt":"查看支付", "query_payment":"查询支付", "change_paymentchannel":"配置支付渠道",
            "add_printcoupon":"发放印制优惠券","view_printcoupon":"查看印制优惠券","change_printcampaign":"管理印制活动",
            "add_printcampaign":"创建印制活动","change_printenrollment":"管理参与用户",
        },
    }
    for app, operations in business_codes.items():
        for operation, label in operations.items():
            AdminPermission.objects.get_or_create(code=f"{app}.{operation}", defaults={"name": label, "permission_type":"api", "is_active":True})

    for code, name, ptype, path, parent_code in defaults:
        permission, new_permission = AdminPermission.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "permission_type": ptype,
                "path": path,
                "parent_code": parent_code,
                "is_active": True,
            },
        )
        if new_role or new_permission:
            AdminRolePermission.objects.get_or_create(role=role, permission=permission)
