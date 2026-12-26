import {
  onActivated,
  onDeactivated,
  onMounted,
  onUnmounted,
  watch,
  type Ref,
} from "vue";

export function usePolling(
  enabled: Ref<boolean>,
  busy: Ref<boolean>,
  reload: () => Promise<void>,
  interval = 15000,
) {
  let active = false;
  let timer: number | undefined;
  function stop() {
    if (timer !== undefined) window.clearInterval(timer);
    timer = undefined;
  }
  function schedule() {
    stop();
    if (active && enabled.value) {
      timer = window.setInterval(() => {
        if (!busy.value && !document.hidden) void reload();
      }, interval);
    }
  }
  function activate() {
    if (active) return;
    active = true;
    schedule();
    if (!busy.value) void reload();
  }
  function deactivate() {
    active = false;
    stop();
  }
  watch(enabled, schedule);
  onMounted(activate);
  onActivated(activate);
  onDeactivated(deactivate);
  onUnmounted(deactivate);
}
