import dayjs from "dayjs";
export function formatDate(raw?: string | null) {
  return raw ? dayjs(raw).format("YYYY-MM-DD HH:mm") : "未设置";
}
export function statusColor(s: string) {
  return (
    {
      submitted: "blue",
      in_production: "cyan",
      needs_info: "orange",
      revision_requested: "orange",
      delivered: "green",
      cancelled: "default",
      rejected: "red",
    } as Record<string, string>
  )[s];
}
