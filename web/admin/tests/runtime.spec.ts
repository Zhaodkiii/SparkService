import { effectScope } from "vue";
import { it, expect, vi } from "vitest";
import axios, { AxiosError } from "axios";
import { useLatestRequest } from "../src/composables/useLatestRequest";
import http from "../src/api/http";
import {
  saveSession,
  clearSession,
  refreshValue,
  currentAccess,
  syncSession,
} from "../src/api/session";

it("keeps the latest search and ignores a superseded rejection", async () => {
  const scope = effectScope();
  const { run, loading } = scope.run(useLatestRequest)!;
  const apply = vi.fn(),
    fail = vi.fn();
  let reject!: (reason: Error) => void, resolve!: (s: string) => void;
  const first = run(
    () =>
      new Promise((_, r) => {
        reject = r;
      }),
    apply,
    fail,
  );
  const next = run(
    () =>
      new Promise<string>((r) => {
        resolve = r;
      }),
    apply,
    fail,
  );
  reject(new Error("old"));
  await first;
  expect(fail).not.toHaveBeenCalled();
  expect(loading.value).toBe(true);
  resolve("current");
  await next;
  expect(apply).toHaveBeenCalledExactlyOnceWith("current");
  expect(loading.value).toBe(false);
  scope.stop();
});

it("ignores a detail response after closing the drawer or leaving the page", async () => {
  const scope = effectScope();
  const { run, reset, loading } = scope.run(useLatestRequest)!;
  const apply = vi.fn();
  const first = run(async () => 1, apply, vi.fn());
  reset();
  await first;
  const second = run(async () => 2, apply, vi.fn());
  scope.stop();
  await second;
  expect(apply).not.toHaveBeenCalled();
  expect(loading.value).toBe(false);
});

it("does not refresh or clear another tab's new employee session", async () => {
  saveSession("a", "ra");
  const mine = localStorage.getItem("admin_login_id")!;
  try {
    localStorage.setItem("admin_login_id", "other");
    localStorage.setItem("admin_access_token", "b");
    localStorage.setItem("admin_refresh_token", "rb");
    expect(refreshValue()).toBeNull();
    const adapter = vi.fn();
    await expect(http.post("/example", {}, { adapter })).rejects.toThrow(
      "会话已变更",
    );
    expect(adapter).not.toHaveBeenCalled();
    expect(syncSession()).toBe(false);
    expect(currentAccess.value).toBe("");
    clearSession();
    expect(localStorage.getItem("admin_refresh_token")).toBe("rb");
  } finally {
    localStorage.setItem("admin_login_id", mine);
    clearSession();
  }
});

it("retries a late 401 with the already rotated token without a second refresh", async () => {
  saveSession("old", "refresh1");
  const refresh = vi
    .spyOn(axios, "post")
    .mockRejectedValue(new Error("unexpected refresh"));
  try {
    let calls = 0;
    const value = await http.get("/example", {
      adapter: async (config) => {
        if (++calls === 1) {
          saveSession("new", "refresh2");
          throw new AxiosError(
            "expired",
            "401",
            config,
            {},
            {
              config,
              status: 401,
              statusText: "unauthorized",
              data: {},
              headers: {},
            },
          );
        }
        return {
          config,
          status: 200,
          statusText: "OK",
          headers: {},
          data: config.headers.Authorization,
        };
      },
    });
    expect(value).toBe("Bearer new");
    expect(calls).toBe(2);
    expect(refresh).not.toHaveBeenCalled();
  } finally {
    refresh.mockRestore();
    clearSession();
  }
});
