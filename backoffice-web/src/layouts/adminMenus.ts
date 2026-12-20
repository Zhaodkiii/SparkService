import type { Router } from 'vue-router';
import type { useAuthStore } from '../stores/auth';
import type { MenuNode } from '../types';
import { mayVisit } from '../router';

export const travelGroups = [
  { path: '/content', name: '手账资源', pages: ['/content/templates', '/content/stickers', '/content/backgrounds', '/content/fonts', '/content/sync'] },
  { path: '/sales', name: '旅行交易与定制', pages: ['/billing/transactions', '/billing', '/diary-customizations/packages', '/diary-customizations', '/growth/invitations'] },
  { path: '/printing', name: '实体书印制', pages: ['/print-orders', '/print-payments', '/print-coupons', '/print-campaigns'] },
  { path: '/support', name: '帮助与反馈', pages: ['/support/tickets', '/support/content', '/support/config'] },
  { path: '/travel-ai', name: '旅行 AI', pages: ['/ai-config/runtime', '/ai-config/production'] },
];
const travelPaths = new Set(travelGroups.flatMap(group => group.pages));
export function buildMenus(
  auth: ReturnType<typeof useAuthStore>,
  router: Pick<Router, 'resolve'>,
  fallbackMenus: MenuNode[],
): MenuNode[] {
  const source = auth.menus.length ? auth.menus : auth.user?.is_superuser ? fallbackMenus : [];
  const codes = new Map(source.flatMap(item => [item, ...(item.children ?? [])])
    .map(item => [item.path, item.code]));
  const hasCatalog = auth.user?.is_superuser && auth.menus.length > 0;
  const result: MenuNode[] = source
    .filter(item => auth.identity_scopes.length === 2 || !['/rbac', '/tasks', '/audit'].includes(item.path))
    .filter(item => item.path !== '/content' && !travelPaths.has(item.path)
      && (auth.user?.is_superuser || item.code !== 'menu:conversations'))
    .map(item => ({ ...item, children: (item.children || []).filter(child => !travelPaths.has(child.path)) }));
  // Old roles may still provide the three channel links at both levels.
  const notifications = result.find(item => item.path === '/notifications');
  const records = notifications?.children?.find(item => item.path === '/notifications/records');
  if (notifications && records?.children?.length) {
    const nested = new Set(records.children.map(item => item.path));
    notifications.children = notifications.children?.filter(item => !nested.has(item.path));
  }
  const travelMenus: MenuNode[] = [];
  for (const group of travelGroups) {
    const children = group.pages.flatMap(path => {
      if (hasCatalog && !codes.has(path)) return [];
      const meta = router.resolve(path).meta;
      return mayVisit(meta, auth) ? [{ code: codes.get(path) ?? path, name: String(meta.title), path, children: [] }] : [];
    });
    if (children.length) travelMenus.push({ code: group.path, name: group.name, path: group.path, children });
  }
  const usersIndex = result.findIndex(item => item.path === '/users');
  const anchor = usersIndex >= 0 ? usersIndex : result.findIndex(item => item.path === '/dashboard');
  result.splice(anchor + 1, 0, ...travelMenus);
  return result;
}
