import { defineStore } from "pinia";
import type { AdminUser, MenuNode } from "../types";
import {
  type AdminProduct,
  adminLogin,
  fetchAdminProfile,
} from "../api/modules/auth";
import {
  clearSession,
  currentAccess,
  saveSession,
  sessionGeneration,
} from "../api/session";

export const useAuthStore = defineStore("auth", {
  state: () => ({
    user: null as AdminUser | null,
    products: [] as AdminProduct[],
    roles: [] as string[],
    identity_scopes: [] as string[],
    permissions: [] as string[],
    platform_permissions: [] as string[],
    menus: [] as MenuNode[],
  }),
  getters: {
    isAuthenticated: () => Boolean(currentAccess.value),
  },
  actions: {
    async login(username: string, password: string, rememberMe = false) {
      this.logout();
      const generation = sessionGeneration;
      try {
        const data = await adminLogin(username, password, rememberMe);
        if (generation !== sessionGeneration) throw new Error("登录请求已失效");
        saveSession(data.access, data.refresh);
        await this.loadProfile();
      } catch (error) {
        if (generation === sessionGeneration) this.logout();
        throw error;
      }
    },
    async loadProfile() {
      const generation = sessionGeneration;
      const data = await fetchAdminProfile();
      if (generation !== sessionGeneration || !currentAccess.value)
        throw new Error("会话已失效");
      this.$patch({
        products: data.products ?? [],
        user: data.user,
        roles: data.roles,
        identity_scopes: data.identity_scopes ?? [],
        permissions: data.permissions,
        platform_permissions: data.platform_permissions ?? [],
        menus: data.menus,
      });
    },
    supports(capability: string, scope?: string) {
      return this.products.some(
        (p) =>
          (!scope || p.scope === scope) && p.capabilities.includes(capability),
      );
    },
    hasPermission(code: string) {
      return !!this.user?.is_superuser || this.permissions.includes(code);
    },
    hasPlatformPermission(code: string) {
      return (
        !!this.user?.is_superuser || this.platform_permissions.includes(code)
      );
    },
    logout() {
      clearSession();
      this.$reset();
    },
  },
});
