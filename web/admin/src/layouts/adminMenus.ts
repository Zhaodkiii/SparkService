import type { Router } from "vue-router";
import type { useAuthStore } from "../stores/auth";
import type { MenuNode } from "../types";
import { mayVisit } from "../router";

import { constantRoutes } from "../router/routes";
const pages =
  constantRoutes.find((route) => route.path === "/")?.children ?? [];
export const travelGroups = [
  { path: "/content", name: "手账资源" },
  { path: "/sales", name: "旅行交易与定制" },
  { path: "/printing", name: "实体书印制" },
  { path: "/support", name: "帮助与反馈" },
  { path: "/travel-ai", name: "旅行 AI" },
].map((group) => ({
  ...group,
  pages: pages
    .filter((route) => route.meta?.navigationGroup === group.path)
    .sort(
      (a, b) =>
        Number(a.meta?.navigationOrder) - Number(b.meta?.navigationOrder),
    )
    .map((route) => route.path),
}));
const travelPaths = new Set(travelGroups.flatMap((group) => group.pages));
export function buildMenus(
  auth: ReturnType<typeof useAuthStore>,
  router: Pick<Router, "resolve">,
): MenuNode[] {
  const source = auth.menus;
  const codes = new Map(
    source
      .flatMap((item) => [item, ...(item.children ?? [])])
      .map((item) => [item.path, item.code]),
  );
  const hasCatalog = auth.user?.is_superuser && auth.menus.length > 0;
  function visible(items: MenuNode[]): MenuNode[] {
    return items.flatMap((item) => {
      if (item.children?.length) {
        const children = visible(item.children);
        return children.length ? [{ ...item, children }] : [];
      }
      const target = router.resolve(item.path);
      return target.matched.length && mayVisit(target.meta, auth) ? [item] : [];
    });
  }
  const result: MenuNode[] = visible(source)
    .filter(
      (item) =>
        item.path !== "/content" &&
        !travelPaths.has(item.path) &&
        (auth.user?.is_superuser || item.code !== "menu:conversations"),
    )
    .map((item) => ({
      ...item,
      children: (item.children || []).filter(
        (child) => !travelPaths.has(child.path),
      ),
    }));
  // Old roles may still provide the three channel links at both levels.
  const notifications = result.find((item) => item.path === "/notifications");
  const records = notifications?.children?.find(
    (item) => item.path === "/notifications/records",
  );
  if (notifications && records?.children?.length) {
    const nested = new Set(records.children.map((item) => item.path));
    notifications.children = notifications.children?.filter(
      (item) => !nested.has(item.path),
    );
  }
  const travelMenus: MenuNode[] = [];
  for (const group of travelGroups) {
    const children = group.pages.flatMap((path) => {
      if (hasCatalog && !codes.has(path)) return [];
      const meta = router.resolve(path).meta;
      return mayVisit(meta, auth)
        ? [
            {
              code: codes.get(path) ?? path,
              name: String(meta.title),
              path,
              children: [],
            },
          ]
        : [];
    });
    if (children.length)
      travelMenus.push({
        code: group.path,
        name: group.name,
        path: group.path,
        children,
      });
  }
  const usersIndex = result.findIndex((item) => item.path === "/users");
  const anchor =
    usersIndex >= 0
      ? usersIndex
      : result.findIndex((item) => item.path === "/dashboard");
  result.splice(anchor + 1, 0, ...travelMenus);
  return result;
}
