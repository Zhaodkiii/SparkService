import http from '../http';

export interface TaskSummaryResponse {
  summary: {
    queues?: Record<"ready" | "scheduled" | "processing" | "failed" | "stale" | "unknown" | "cleanup_due" | "cleanup_failed", number>;
    history_enabled?: boolean;
    window_hours: number;
    total_recent: number;
    status_counter: Record<string, number>;
    periodic_total: number;
    periodic_enabled: number;
    periodic_disabled: number;
    failure_rate: number;
    running_like: number;
    business_counter: {
      notification: {
        total: number;
        success: number;
        failure: number;
        running: number;
      };
      deactivation: {
        total: number;
        success: number;
        failure: number;
        running: number;
      };
    };
  };
  recent_tasks: Array<{
    task_id: string;
    task_name: string;
    status: string;
    date_done: string;
    has_traceback: boolean;
  }>;
}

export function fetchTaskDashboard(params?: { window_hours?: number; limit?: number }) {
  return http.get<unknown, TaskSummaryResponse>('/api/admin/v1/tasks/dashboard/', { params });
}

export interface TaskManagerStatusResponse {
  host: string;
  worker: { pid: number | null; running: boolean };
  beat: { pid: number | null; running: boolean | null };
  preset_processor?: {
    enabled: boolean;
    pid: number | null;
    running: boolean;
    healthy: boolean;
    connected: boolean;
    error: string;
    queued: number;
    processing: number;
    current_job: string | null;
    current_scope?: 'public' | 'customization' | null;
    last_seen: number | null;
  };
  overall_running: boolean | null;
  overall_healthy?: boolean | null;
  ping: {
    healthy: boolean;
    returncode: number;
    output: string;
    error: string;
  };
  registered_tasks?: {
    healthy: boolean;
    required: string[];
    registered: string[];
    missing: string[];
    all_healthy?: boolean;
    all_required?: string[];
    all_registered?: string[];
    all_missing?: string[];
    inventory?: Array<{ name: string; domain: string; queue: string; registered: boolean }>;
    returncode: number;
    output: string;
    error: string;
  };
  redis: {
    healthy: boolean;
    display: string;
    error: string;
    local_manageable?: boolean;
    /** @deprecated 与 local_manageable 相同，兼容旧后端 */
    local_start_available?: boolean;
  };
  worker_queues?: string[] | null;
  configured_queues?: string[];
  missing_queues?: string[] | null;
  local_control?: boolean;
  chat_ai?: {
    server_runs_enabled: boolean;
    run_executor: string;
  };
  run_dir: string;
  log_dir: string;
}

export interface TaskManagerControlResponse {
  action: 'start' | 'stop' | 'restart' | 'start_redis' | 'stop_redis';
  operations: Array<{ name: string; action: string; pid?: number }>;
  status: TaskManagerStatusResponse;
}

export function fetchTaskManagerStatus() {
  return http.get<unknown, TaskManagerStatusResponse>('/api/admin/v1/tasks/manager/status/');
}

export function controlTaskManager(action: 'start' | 'stop' | 'restart' | 'start_redis' | 'stop_redis') {
  return http.post<unknown, TaskManagerControlResponse>(`/api/admin/v1/tasks/manager/${action}/`, {});
}
