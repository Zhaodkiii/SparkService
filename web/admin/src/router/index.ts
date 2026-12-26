import { createRouter, createWebHistory } from "vue-router";
import { constantRoutes } from "./routes";
import { sessionGeneration } from "../api/session";
import { useAuthStore } from "../stores/auth";

const router = createRouter({
  history: createWebHistory(),
  routes: constantRoutes,
});

router.beforeEach(async (to) => {
  const auth = useAuthStore();

  if (to.meta.public) {
    return true;
  }

  if (!auth.isAuthenticated) {
    return "/login";
  }

  if (!auth.user) {
    const generation = sessionGeneration;
    try {
      await auth.loadProfile();
    } catch {
      if (generation !== sessionGeneration) return false;
      auth.logout();
      return "/login";
    }
  }

  return mayVisit(to.meta, auth) || "/dashboard";
});

export function mayVisit(
  meta: import("vue-router").RouteMeta,
  auth: ReturnType<typeof useAuthStore>,
) {
  if (
    typeof meta.platformPermission === "string" &&
    !auth.hasPlatformPermission(meta.platformPermission)
  )
    return false;
  if (
    meta.materialAccess &&
    ![
      "diary_presets.change_template",
      "material_library.view_materiallibrary",
      "material_library.change_materiallibrary",
      "material_library.publish_materiallibrary",
      "material_library.takedown_materiallibrary",
    ].some((p) => auth.hasPermission(p))
  )
    return false;
  if (
    meta.couponAccess &&
    !auth.user?.is_superuser &&
    !["view_printcoupon", "add_printcoupon"].some((p) =>
      auth.hasPermission("print_orders." + p),
    )
  )
    return false;
  if (
    meta.paymentAccess &&
    ![
      "view_paymentattempt",
      "query_payment",
      "refund_order",
      "change_paymentchannel",
    ].some((p) => auth.hasPermission("print_orders." + p))
  )
    return false;
  if (meta.superAdminOnly && !auth.user?.is_superuser) {
    return false;
  }
  if (
    typeof meta.requiredPermission === "string" &&
    !auth.hasPermission(meta.requiredPermission)
  ) {
    return false;
  }

  return true;
}

export default router;
