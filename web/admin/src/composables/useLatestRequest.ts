import { onScopeDispose, ref } from "vue";

// Each independently loading panel owns a sequence and a busy indicator.
export function useLatestRequest() {
  const loading = ref(false);
  let sequence = 0;
  let disposed = false;
  function reset() {
    sequence++;
    loading.value = false;
  }
  onScopeDispose(() => {
    disposed = true;
    reset();
  });
  async function run<T>(
    request: () => Promise<T>,
    apply: (value: T) => void,
    onError: (error: unknown) => void,
  ) {
    if (disposed) return;
    const current = ++sequence;
    loading.value = true;
    try {
      const result = await request();
      if (current === sequence) apply(result);
    } catch (error) {
      if (current === sequence) onError(error);
    } finally {
      if (current === sequence) loading.value = false;
    }
  }
  return { run, reset, loading };
}
