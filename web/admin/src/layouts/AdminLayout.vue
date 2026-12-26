<template>
  <a-layout class="layout-root">
    <a-layout-sider class="admin-sidebar" :collapsed="collapsed" collapsible @collapse="(v: boolean) => (collapsed = v)">
      <div class="logo">Spark Admin</div>
      <a-menu
        theme="dark"
        mode="inline"
        :selected-keys="[route.path]"
        :open-keys="openKeys"
        @openChange="onOpenChange"
        @click="onMenuClick"
      >
        <template v-for="item in menuItems" :key="item.key">
          <a-sub-menu v-if="item.children?.length" :key="item.key">
            <template #title>{{ item.label }}</template>
            <template v-for="child in item.children" :key="child.key">
              <a-sub-menu v-if="child.children?.length" :key="child.key">
                <template #title>{{ child.label }}</template>
                <a-menu-item v-for="grand in child.children" :key="grand.key">{{ grand.label }}</a-menu-item>
              </a-sub-menu>
              <a-menu-item v-else :key="child.key">{{ child.label }}</a-menu-item>
            </template>
          </a-sub-menu>
          <a-menu-item v-else :key="item.key">{{ item.label }}</a-menu-item>
        </template>
      </a-menu>
    </a-layout-sider>
    <a-layout>
      <a-layout-header class="header-bar">
        <div>{{ auth.user?.username }}</div>
        <a-button type="link" @click="logout">退出登录</a-button>
      </a-layout-header>
      <div class="tabs-wrap">
        <a-tabs
          hide-add
          type="editable-card"
          :active-key="activeKey"
          @change="onTabChange"
          @edit="onTabEdit"
        >
          <a-tab-pane
            v-for="tab in tabs"
            :key="tab.key"
            :tab="tab.title"
            :closable="tab.closable"
          />
        </a-tabs>
      </div>
      <a-layout-content class="content-area">
        <router-view v-slot="{ Component, route: currentRoute }">
          <keep-alive :max="20">
            <component
              :is="Component"
              v-if="Component && currentRoute.meta.keepAlive"
              :key="tabCacheKey(currentRoute.fullPath)"
            />
          </keep-alive>
          <component v-if="Component && !currentRoute.meta.keepAlive" :is="Component" :key="currentRoute.fullPath" />
        </router-view>
      </a-layout-content>
    </a-layout>
  </a-layout>
</template>

<script setup lang="ts">
import { computed, provide, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { buildMenus, travelGroups } from './adminMenus';
import { useAuthStore } from '../stores/auth';
import { updateTabTitleKey } from '../composables/useAdminTabs';

interface TabItem {
  key: string;
  title: string;
  closable: boolean;
}

const collapsed = ref(false);
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const activeKey = computed(() => route.fullPath);
const openKeys = ref<string[]>([]);
const tabs = reactive<TabItem[]>([{ key: '/dashboard', title: '仪表盘', closable: false }]);
const routeCacheVersion = reactive<Record<string, number>>({});
const notificationRecordPaths = new Set([
  '/notifications/records/all',
  '/notifications/apns',
  '/notifications/sms',
  '/notifications/email',
]);

function tabCacheKey(path: string) {
  return `${path}::${routeCacheVersion[path] ?? 0}`;
}

function updateTabTitle(path: string, title: string) {
  const tab = tabs.find((item) => item.key === path);
  if (tab) {
    tab.title = title;
  }
}

provide(updateTabTitleKey, updateTabTitle);

const menus = computed(() => buildMenus(auth, router));

const menuItems = computed(() =>
  menus.value.map((item) => ({
    key: item.path,
    label: item.name,
    children: (item.children || []).map((child) => ({
      key: child.path,
      label: child.name,
      children: (child.children || []).map((grand) => ({ key: grand.path, label: grand.name })),
    })),
  })),
);

function resolveOpenKeys(path: string) {
  const travelGroup = travelGroups.find(group => group.pages.some(page => path === page || path.startsWith(page + '/')));
  if (travelGroup) return [travelGroup.path];
  if (path.startsWith('/ai-config/')) {
    return ['/ai-config'];
  }
  if (path.startsWith('/notifications/')) {
    return notificationRecordPaths.has(path) ? ['/notifications', '/notifications/records'] : ['/notifications'];
  }
  if (path.startsWith('/version/')) {
    return ['/version'];
  }
  if (path === '/tasks' || path.startsWith('/tasks/')) {
    return ['/tasks'];
  }
  if (path.startsWith('/users/')) {
    return ['/users'];
  }
  if (path.startsWith('/conversations/')) {
    return ['/conversations'];
  }
  if (path.startsWith('/medical-data/')) {
    return ['/medical-data'];
  }
  if (path.startsWith('/articles/')) {
    return ['/articles'];
  }
  if (path.startsWith('/audit/')) {
    return ['/audit'];
  }
  return [];
}

watch(
  () => route.fullPath,
  (path) => {
    if (path === '/login' || path === '/') {
      return;
    }
    const exists = tabs.some((tab) => tab.key === path);
    if (!exists) {
      tabs.push({
        key: path,
        title: String(route.meta.title || path),
        closable: path !== '/dashboard',
      });
    }
    openKeys.value = resolveOpenKeys(route.path);
  },
  { immediate: true },
);

function onMenuClick(info: { key: string }) {
  if (info.key === '/ai-config') {
    router.push('/ai-config/scenarios');
    return;
  }
  if (info.key === '/version') {
    router.push('/version/configs');
    return;
  }
  if (info.key === '/conversations') {
    router.push('/conversations/users');
    return;
  }
  if (info.key === '/medical-data') {
    router.push('/medical-data/users');
    return;
  }
  if (info.key === '/articles') {
    router.push('/articles/overview');
    return;
  }
  router.push(info.key);
}

function onTabChange(key: string) {
  router.push(key);
}

function onTabEdit(targetKey: string | MouseEvent | KeyboardEvent, action: 'add' | 'remove') {
  if (action !== 'remove') {
    return;
  }
  const key = String(targetKey);
  const index = tabs.findIndex((tab) => tab.key === key);
  if (index < 0 || !tabs[index].closable) {
    return;
  }
  tabs.splice(index, 1);
  routeCacheVersion[key] = (routeCacheVersion[key] ?? 0) + 1;

  if (route.fullPath === key) {
    const fallback = tabs[index - 1] || tabs[index] || tabs[0];
    router.push(fallback?.key || '/dashboard');
  }
}

function onOpenChange(keys: string[]) {
  openKeys.value = keys;
}

function logout() {
  auth.logout();
  router.replace('/login');
}
</script>

<style scoped>
.layout-root {
  min-height: 100vh;
}
.admin-sidebar {
  position: sticky;
  top: 0;
  height: 100vh;
  height: 100dvh;
}
.admin-sidebar :deep(.ant-layout-sider-children) {
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
}
.logo {
  height: 48px;
  margin: 8px;
  color: #fff;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}
.header-bar {
  background: #fff;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 16px;
}
.tabs-wrap {
  background: #fff;
  padding: 8px 16px 0;
}
.content-area {
  margin: 16px;
  background: #fff;
  padding: 16px;
}
</style>
