import http from "../http";
import { endpoints } from "../endpoints";

const base = endpoints.customizations;
export const get = <T>(path: string) => http.get<unknown, T>(base + path);
export const post = <T>(path: string, data: unknown, key?: string) =>
  http.post<unknown, T>(
    base + path,
    data,
    key ? { headers: { "Idempotency-Key": key } } : undefined,
  );
