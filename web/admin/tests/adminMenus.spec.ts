import { describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { createPinia } from "pinia";
import { buildMenus, travelGroups } from "../src/layouts/adminMenus";
import { constantRoutes } from "../src/router/routes";
import { useAuthStore } from "../src/stores/auth";
import type { AdminUser, MenuNode } from "../src/types";

const router = createRouter({
  history: createMemoryHistory(),
  routes: constantRoutes,
});
function profile(superuser: boolean, permissions: string[] = []) {
  const auth = useAuthStore(createPinia());
  auth.user = { is_superuser: superuser } as AdminUser;
  auth.permissions = permissions;
  auth.identity_scopes = superuser ? ["health", "travel"] : ["travel"];
  return auth;
}
const item = (path: string, children: MenuNode[] = []): MenuNode => ({
  path,
  code: path,
  name: path,
  children,
});
const leaves = (nodes: MenuNode[]): string[] =>
  nodes.flatMap((n) => (n.children?.length ? leaves(n.children) : [n.path]));

describe("merged sidebar", () => {
  it("shows each TravelDiary entry once, with campaign details reachable by route", () => {
    const auth = profile(true);
    const pages = travelGroups.flatMap((g) => g.pages);
    auth.menus = pages.map((path) => item(path));
    const paths = leaves(buildMenus(auth, router));
    expect(paths).toHaveLength(19);
    expect(new Set(paths).size).toBe(19);
    const details = [
      "/print-campaigns/configure",
      "/print-campaigns/participants",
    ];
    for (const path of [...paths, ...details]) {
      const route = router.resolve(path);
      expect(route.meta.title).toBeTruthy();
      expect(route.matched.at(-1)?.components?.default).toBeTypeOf("function");
    }
    expect(router.resolve("/diary-presets").matched.at(-1)?.redirect).toBe(
      "/content/templates",
    );
    expect(router.resolve("/materials").matched.at(-1)?.redirect).toBeTypeOf(
      "function",
    );
  });
  it("places the travel groups just below user management", () => {
    const auth = profile(true);
    auth.menus = [
      item("/dashboard"),
      item("/users"),
      item("/audit"),
      ...travelGroups.flatMap((g) => g.pages.map((path) => item(path))),
    ];
    const menus = buildMenus(auth, router);
    expect(menus.map((m) => m.path)).toEqual([
      "/dashboard",
      "/users",
      "/content",
      "/sales",
      "/printing",
      "/support",
      "/travel-ai",
      "/audit",
    ]);
  });
  it("omits disabled pages from the active superuser catalog", () => {
    const auth = profile(true);
    auth.menus = [item("/dashboard"), item("/support/tickets")];
    expect(leaves(buildMenus(auth, router))).toEqual([
      "/dashboard",
      "/support/tickets",
    ]);
  });
  it("requires actual business permissions even if a menu row exists", () => {
    const auth = profile(false, [
      "support_center.view_ticket",
      "billing.view_transactions",
    ]);
    auth.menus = [
      item("/print-orders"),
      item("/content/sync"),
      item("/support/config"),
    ];
    expect(leaves(buildMenus(auth, router))).toEqual([
      "/billing/transactions",
      "/support/tickets",
    ]);
  });
  it("retains legacy notification links when the nested link is not assigned", () => {
    const auth = profile(false);
    const sms = item("/notifications/sms");
    const email = item("/notifications/email");
    auth.menus = [
      item("/notifications", [
        sms,
        email,
        item("/notifications/records", [sms]),
      ]),
    ];
    expect(leaves(buildMenus(auth, router)).sort()).toEqual([
      email.path,
      sms.path,
    ]);
  });
});
