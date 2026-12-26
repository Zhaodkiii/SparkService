// Retain a key only while a submission may still need a retry.
export function campaignRequest(next: () => string = () => crypto.randomUUID()) {
  let pending: { body: string; key: string } | undefined;
  return {
    key(payload: unknown) {
      const body = JSON.stringify(payload);
      if (pending?.body !== body) pending = { body, key: next() };
      return pending.key;
    },
    clear() {
      pending = undefined;
    },
  };
}
