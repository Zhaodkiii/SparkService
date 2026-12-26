"""Product boundaries. Importable without Django by the release packager."""

LOCAL_APPS = (
    "accounts",
    "ai_config",
    "chat_sync",
    "medical",
    "nutrition",
    "task_system",
    "file_manager",
    "app_version",
    "content",
    "notification_center",
    "backoffice",
    "subscriptions",
    "zdk_migration",
    "ai_production",
    "ai_runtime",
    "public_experience.apps.PublicExperienceConfig",
    "diary_presets",
    "diary_customizations",
    "resource_queue",
    "print_orders",
    "regions",
    "support_center",
    "material_library",
    "font_library",
    "billing",
)
TRAVEL_LABELS = {
    "billing",
    "diary_presets",
    "material_library",
    "font_library",
    "print_orders",
    "public_experience",
    "support_center",
    "ai_production",
    "diary_customizations",
    "resource_queue",
    "ai_runtime",
}
TRAVEL = (
    "ai-production",
    "ai-runtime",
    "billing",
    "experience",
    "diary-presets",
    "diary-customizations",
    "materials",
    "fonts",
    "print",
    "regions",
    "support",
)
ADMIN_TRAVEL = (
    "fonts",
    "billing",
    "materials",
    "ai-production",
    "ai-runtime",
    "experience",
    "diary-presets",
    "diary-customizations",
    "print",
    "support",
    "content-sync",
)
ADMIN_SHARED = (
    "auth",
    "users",
    "devices",
    "deactivations",
    "dashboard",
    "notification-center",
    "notifications",
    "applications",
    "channel-settings",
)
SHARED = (
    "auth",
    "accounts",
    "device",
    "otp",
    "deactivation",
    "files",
    "oss",
    "version",
)

HEALTH_LABELS = {
    "medical",
    "nutrition",
    "task_system",
    "ai_config",
    "chat_sync",
    "subscriptions",
}
SHARED_LABELS = {
    "accounts",
    "file_manager",
    "app_version",
    "content",
    "notification_center",
    "backoffice",
    "zdk_migration",
    "regions",
}
ADMIN_PRODUCTS = (
    {
        "scope": "cn.Zhaodk.Health",
        "name": "健康",
        "capabilities": ["health_dashboard", "pro"],
        "clients": [
            {"id": "cn.Zhaodk.Health", "name": "健康"},
            {"id": "cn.Zhaodk.MedicineBox", "name": "药盒"},
        ],
    },
    {
        "scope": "cn.zhaodk.TravelDiary",
        "name": "旅行",
        "capabilities": ["travel_dashboard"],
        "clients": [{"id": "cn.zhaodk.TravelDiary", "name": "旅行手账"}],
    },
)

# These are import roots, not new Django app names.
SOURCE_ROOTS = ("shared", "products/health", "products/travel")
APP_DIRECTORIES = {
    **{label: f"shared/{label}" for label in SHARED_LABELS},
    **{label: f"products/health/{label}" for label in HEALTH_LABELS},
    **{label: f"products/travel/{label}" for label in TRAVEL_LABELS},
    "backoffice": "backoffice",
}
PACKAGE_ROOTS = (
    "SparkService",
    "config",
    "infrastructure",
    "common",
    "shared",
    "products",
    "backoffice",
    "scripts",
    "deployment",
)
if __name__ == "__main__":
    print("\n".join(PACKAGE_ROOTS))
