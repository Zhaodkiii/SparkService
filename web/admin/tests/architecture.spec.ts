import { it, vi, expect } from "vitest";
import { shallowMount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import { useAuthStore } from "../src/stores/auth";
import Roles from "../src/views/RBACView.vue";
import * as api from "../src/api/modules/rbac";
import * as authApi from "../src/api/modules/auth";
vi.mock("../src/api/modules/rbac", () => ({
  fetchRoles: async () => [],
  fetchPermissions: async () => [],
  fetchRolePermissions: vi.fn(),
  assignRolePermissions: vi.fn(),
  createRole: vi.fn(),
}));
vi.mock("ant-design-vue", () => ({ message: { success: vi.fn() } }));
vi.mock("../src/api/modules/auth", () => ({
  adminLogin: vi.fn(),
  fetchAdminProfile: vi.fn(),
}));
it("rapid selection", async () => {
  const w = shallowMount(Roles, {
    global: { stubs: { "a-row": true }, config: { warnHandler: () => {} } },
  });
  const vm = w.vm as any;
  let done: any;
  vi.mocked(api.fetchRolePermissions)
    .mockImplementationOnce(
      () =>
        new Promise((r) => {
          done = r;
        }),
    )
    .mockResolvedValueOnce({ role_id: 2, permission_codes: ["role-B"] });
  const a = vm.roleSelection.onChange([1]);
  await vm.roleSelection.onChange([2]);
  done({ role_id: 1, permission_codes: ["role-A"] });
  await a;
  vi.mocked(api.assignRolePermissions).mockResolvedValueOnce({
    role_id: 2,
    permission_codes: ["role-B"],
  });
  await vm.onAssignPermissions();
  w.unmount();
  expect(api.assignRolePermissions).toHaveBeenCalledWith(
    2,
    ["role-B"],
    ["role-B"],
  );
});
it("profile failure", async () => {
  const auth = useAuthStore(createPinia());
  vi.mocked(authApi.adminLogin).mockResolvedValue({
    access: "sample",
    refresh: "sample",
    user: { id: 1 },
  } as any);
  vi.mocked(authApi.fetchAdminProfile).mockRejectedValue(new Error("timeout"));
  await expect(auth.login("admin", "test")).rejects.toThrow();
  expect(auth.isAuthenticated).toBe(false);
  expect(auth.user).toBeNull();
  expect(auth.menus.length).toBe(0);
});
import { h, KeepAlive, defineComponent, ref, nextTick } from "vue";
import { mount } from "@vue/test-utils";
import Tasks from "../src/views/TasksDashboardView.vue";
import * as taskApi from "../src/api/modules/tasks";
vi.mock("../src/api/modules/tasks", () => ({
  fetchTaskDashboard: vi.fn(async () => null),
}));
it("cached task polling", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const visible = ref(true);
  const wrapper = mount(
    defineComponent({
      setup() {
        return () =>
          h(KeepAlive, null, () => (visible.value ? h(Tasks) : h("div")));
      },
    }),
    {
      global: {
        stubs: {
          "a-card": true,
          "a-table": true,
          "a-row": true,
          "a-drawer": true,
          "a-modal": true,
        },
        config: { warnHandler: () => {} },
      },
    },
  );
  await flushPromises();
  visible.value = false;
  await nextTick();
  const prior = vi.mocked(taskApi.fetchTaskDashboard).mock.calls.length;
  await vi.advanceTimersByTimeAsync(30000);
  expect(vi.mocked(taskApi.fetchTaskDashboard).mock.calls.length - prior).toBe(
    0,
  );
  wrapper.unmount();
  vi.useRealTimers();
});

it("does not restore a session if logout wins a pending login", async () => {
  const auth = useAuthStore(createPinia());
  let finish!: (data: Awaited<ReturnType<typeof authApi.adminLogin>>) => void;
  vi.mocked(authApi.adminLogin).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const request = auth.login("admin", "test");
  auth.logout();
  finish({ access: "late", refresh: "late", user: { id: 1 } } as Awaited<
    ReturnType<typeof authApi.adminLogin>
  >);
  await expect(request).rejects.toThrow();
  expect(auth.isAuthenticated).toBe(false);
  expect(auth.user).toBeNull();
  expect(localStorage.getItem("admin_refresh_token")).toBeNull();
});

import http from "../src/api/http";
import { clearSession, saveSession } from "../src/api/session";

it("keeps plain business codes and unwraps admin envelopes", async () => {
  const read = (data: unknown) =>
    http.get("/contract", {
      adapter: async (config) => ({
        config,
        data,
        status: 200,
        statusText: "OK",
        headers: {},
      }),
    });
  const raw = { code: 123, name: "example" };
  expect(await read(raw)).toEqual(raw);
  expect(await read({ code: 0, msg: "success", data: raw })).toEqual(raw);
  await expect(read({ code: 17, msg: "failed", data: null })).rejects.toThrow(
    "failed",
  );
});

it("discards an old response after switching staff accounts", async () => {
  saveSession("first", "first");
  try {
    const response = http.get("/contract", {
      adapter: async (config) => {
        clearSession();
        saveSession("second", "second");
        return {
          config,
          data: { name: "old" },
          status: 200,
          statusText: "OK",
          headers: {},
        };
      },
    });
    await expect(response).rejects.toThrow("会话已变更");
  } finally {
    clearSession();
  }
});

it("negotiates the admin JSON contract and keeps legacy responses readable", async () => {
  const { default: http } = await import("../src/api/http");
  for (const [url, negotiated] of [
    ["/api/admin/v1/roles/", true],
    ["/api/v1/auth/profile/", false],
  ] as const) {
    for (const data of [
      { id: 7 },
      { code: 0, msg: "success", data: { id: 7 } },
    ]) {
      const result = await http.get(url, {
        adapter: async (config) => {
          expect(
            config.headers.Accept ===
              "application/json; profile=spark-admin-v1",
          ).toBe(negotiated);
          return { config, data, status: 200, statusText: "OK", headers: {} };
        },
      });
      expect(result).toEqual({ id: 7 });
    }
  }
});
