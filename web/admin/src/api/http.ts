import {
  currentAccess,
  sameLogin,
  sessionGeneration,
  refreshValue,
  saveSession,
  clearSession,
} from "./session";
import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";
import type { ApiEnvelope } from "../types";

const baseURL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

const http = axios.create({
  baseURL,
  timeout: 15000,
});

type RequestWithRetry = InternalAxiosRequestConfig & {
  _retry?: boolean;
  generation?: number;
};

let refreshGeneration = -1;
let refreshPromise: Promise<void> | null = null;

function refreshAccessToken(): Promise<void> {
  if (refreshPromise && refreshGeneration === sessionGeneration) {
    return refreshPromise;
  }
  const generation = sessionGeneration;
  refreshGeneration = generation;
  refreshPromise = (async () => {
    const refresh = refreshValue();
    if (!refresh) {
      throw new Error("no_refresh_token");
    }
    const { data } = await axios.post<{
      access?: string;
      access_token?: string;
      refresh?: string | null;
      refresh_token?: string | null;
    }>(
      `${baseURL}/api/v1/auth/token/refresh/`,
      { refresh },
      { timeout: 15000 },
    );
    const access = data?.access ?? data?.access_token;
    if (!access) {
      throw new Error("refresh_no_access");
    }
    if (sessionGeneration !== generation || refreshValue() !== refresh)
      throw new Error("session_changed");
    const rotatedRefresh = data?.refresh ?? data?.refresh_token;
    saveSession(access, rotatedRefresh || refresh);
  })().finally(() => {
    if (generation === refreshGeneration) refreshPromise = null;
  });
  return refreshPromise;
}

export class ApiError extends Error {
  status?: number;
  readonly businessCode?: number;
  constructor(message: string, status?: number, businessCode?: number) {
    super(message);
    this.businessCode = businessCode;
    this.name = "ApiError";
    this.status = status;
  }
}
function describeError(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(describeError).join("；");
  if (value && typeof value === "object")
    return Object.entries(value)
      .map(([key, v]) =>
        ["detail", "non_field_errors"].includes(key)
          ? describeError(v)
          : `${key}：${describeError(v)}`,
      )
      .join("；");
  return "";
}
function toDisplayError(error: AxiosError): Error {
  const status = error.response?.status;
  const body = error.response?.data as Record<string, unknown> | undefined;
  const contentType = String(error.response?.headers?.["content-type"] ?? "");
  const isHtml =
    contentType.includes("text/html") ||
    (typeof body === "string" &&
      /^\s*(?:<!doctype\s+html|<html\b)/i.test(body));
  if (isHtml) {
    const message =
      status === 404
        ? "请求的接口不存在，请检查后端版本和接口地址；本地更新后请重启 API 服务"
        : status === 502 || status === 503 || status === 504
          ? "后端服务暂不可用，请稍后重试"
          : "服务器返回异常，请稍后重试或联系管理员";
    return new ApiError(message, status);
  }
  return new ApiError(
    status === 401
      ? "登录已过期，请重新登录"
      : describeError(body?.msg ?? body?.detail ?? body) ||
        error.message ||
        "请求失败",
    status,
    typeof body?.code === "number" ? body.code : undefined,
  );
}

http.interceptors.request.use((config: RequestWithRetry) => {
  if (
    config.url?.startsWith("/api/admin/v1/") &&
    (!config.responseType || config.responseType === "json")
  ) {
    config.headers.Accept = "application/json; profile=spark-admin-v1";
  }
  config.generation ??= sessionGeneration;
  if (!sameLogin() || config.generation !== sessionGeneration)
    throw new Error("会话已变更");
  const token = currentAccess.value;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

http.interceptors.response.use(
  (response) => {
    if (
      !sameLogin() ||
      (response.config as RequestWithRetry).generation !== sessionGeneration
    )
      throw new Error("会话已变更");
    const payload = response.data as ApiEnvelope<unknown>;
    if (
      payload &&
      typeof payload === "object" &&
      typeof payload.code === "number" &&
      "msg" in payload &&
      "data" in payload
    ) {
      if (payload.code !== 0) {
        const m = payload.msg;
        let text = "Request failed";
        if (typeof m === "string") {
          text = m;
        } else if (m && typeof m === "object" && "detail" in m) {
          const d = (m as { detail?: string }).detail;
          if (typeof d === "string") {
            text = d;
          }
        }
        return Promise.reject(
          new ApiError(describeError(m) || text, response.status, payload.code),
        );
      }
      return payload.data;
    }
    return response.data;
  },
  async (error: AxiosError) => {
    const original = error.config as RequestWithRetry | undefined;
    if (!sameLogin() || (original && original.generation !== sessionGeneration))
      throw new Error("会话已变更");
    const status = error.response?.status;

    if (
      status === 401 &&
      original &&
      !original._retry &&
      !original.url?.endsWith("/auth/login/")
    ) {
      const priorRefresh = refreshValue();
      original._retry = true;
      try {
        // A late 401 can arrive after another request has already rotated the token.
        if (
          !currentAccess.value ||
          original.headers.Authorization === `Bearer ${currentAccess.value}`
        ) {
          await refreshAccessToken();
        }
        if (original.generation !== sessionGeneration || !sameLogin())
          throw new Error("会话已变更");
        const token = currentAccess.value;
        if (token) {
          original.headers.Authorization = `Bearer ${token}`;
          return http(original);
        }
        return Promise.reject(new Error("登录已过期，请重新登录"));
      } catch {
        if (
          !sameLogin() ||
          original.generation !== sessionGeneration ||
          priorRefresh !== refreshValue()
        )
          return Promise.reject(new Error("会话已变更"));
        clearSession();
        if (
          typeof window !== "undefined" &&
          !window.location.pathname.includes("/login")
        ) {
          window.location.assign("/login");
        }
        return Promise.reject(new Error("登录已过期，请重新登录"));
      }
    }

    return Promise.reject(
      error instanceof AxiosError ? toDisplayError(error) : error,
    );
  },
);

export default http;
