import { endpoints } from "../../api/endpoints";
import {
  ref,
  computed,
  onMounted,
  onBeforeUnmount,
  watch,
} from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { Modal, message } from "ant-design-vue";
import type { FormInstance } from "ant-design-vue";
import http from "../../api/http";
import { useAuthStore } from "../../stores/auth";
import {
  kinds,
  modes,
  kindLabel,
  policyLabel,
  formatDate,
  policyFromOffer,
  normalizePolicy,
  rights,
} from "../../features/billing/policy";
export function useBilling() {
  const auth = useAuthStore(),
    route = useRoute(),
    router = useRouter();

  const base = endpoints.billing + "content-offers/",
    catalog = endpoints.billing + "content-catalog/";

  const canEdit = computed(() =>
      auth.hasPermission("billing.change_pricing_draft"),
    ),
    canPublish = computed(() => auth.hasPermission("billing.publish_pricing"));

  const rows = ref<any[]>([]),
    total = ref(0),
    page = ref(1),
    pageSize = ref(20),
    loading = ref(false),
    error = ref(""),
    testMode = ref(false),
    notice = ref("");

  const filters = ref({
    q: "",
    target_kind: "",
    status: "",
    access_mode: "",
    availability: "",
  });
  let listSequence = 0;

  const selected = ref<any>(null),
    draft = ref<any>({}),
    baseline = ref(""),
    savedBody = ref<string | null>(null),
    draftHash = ref<string | null>(null),
    preview = ref<any>(null),
    stale = ref<any>(null),
    busy = ref(false),
    detailLoading = ref(false),
    detailError = ref(""),
    activeTab = ref("edit"),
    history = ref<any[]>([]),
    policyForm = ref<FormInstance>();
  let detailSequence = 0;

  const dirty = computed(
    () =>
      !!selected.value &&
      !detailLoading.value &&
      baseline.value !== JSON.stringify(normalizePolicy(draft.value)),
  );

  const unsaved = computed(
    () => savedBody.value !== JSON.stringify(normalizePolicy(draft.value)),
  );

  const diamond = computed(() =>
    ["diamond_only", "pro_or_diamond"].includes(draft.value.access_mode),
  );

  const bundleOptions = ref<any[]>([]),
    bundleQuery = ref(""),
    bundlePage = ref(1),
    bundleTotal = ref(0),
    bundleBusy = ref(false);
  let bundleSequence = 0;

  const bundleName = (id: string) =>
    bundleOptions.value.find((x) => x.value === id)?.label || id;

  const bundleIds = computed({
    get: () => draft.value.bundled_grants?.map((g: any) => g.target_id) || [],
    set: (ids: string[]) =>
      (draft.value.bundled_grants = ids.map((target_id) => ({
        target_kind: "sticker_library",
        target_id,
      }))),
  });

  const picker = ref(false),
    pickerRows = ref<any[]>([]),
    pickerTotal = ref(0),
    pickerPage = ref(1),
    pickerBusy = ref(false),
    pickerError = ref(""),
    pickerFilters = ref({ q: "", target_kind: "", status: "" });
  let pickerSequence = 0;

  const viewportWidth = ref(window.innerWidth);

  function updateViewport() {
    viewportWidth.value = window.innerWidth;
  }

  const columns = computed(() => [
    { title: "内容", key: "content", width: 260 },
    { title: "当前生效策略", key: "policy", width: 220 },
    { title: "待发布变更", key: "draft", width: 220 },
    ...(viewportWidth.value > 1200
      ? [{ title: "最近修改", key: "updated", width: 175 }]
      : []),
    { title: "操作", key: "action", fixed: "right" as const, width: 150 },
  ]);

  const batchOpen = ref(false),
    batchBusy = ref(false),
    batchRows = ref<any[]>([]);

  const rowKey = (r: any) => r.target_kind + ":" + r.target_id;

  const selectedKeys = computed(() => batchRows.value.map(rowKey));

  function selectRows(keys: (string | number)[], records: any[]) {
    if (keys.length > 100) {
      message.warning("每次最多选择 100 项内容");
      return;
    }
    const existing = new Map(
      [...batchRows.value, ...records].map((r) => [rowKey(r), r]),
    );
    batchRows.value = keys.map((k) => existing.get(String(k))).filter(Boolean);
  }

  function toggleRow(row: any, checked: boolean) {
    const keys = selectedKeys.value.filter((k) => k !== rowKey(row));
    if (checked) keys.push(rowKey(row));
    selectRows(keys, [row]);
  }

  function clearBatch() {
    batchRows.value = [];
  }

  function batchSaved(result: any) {
    batchOpen.value = false;
    clearBatch();
    notice.value = result.published_count
      ? `已批量发布 ${result.published_count} 项内容策略。`
      : `已保存 ${result.saved_count} 项草稿，跳过 ${result.skipped_count} 项。`;
    void load();
  }

  const rules = {
    change_reason: [
      { required: true, whitespace: true, message: "请填写本次变更的原因" },
      { max: 500, message: "最多 500 字" },
    ],
    diamond_price: [
      {
        validator: async (_: unknown, v: unknown) => {
          if (
            typeof v !== "number" ||
            !Number.isInteger(v) ||
            v < 1 ||
            v > 1000000
          )
            throw Error("请输入 1 至 1000000 的整数钻石价格");
        },
      },
    ],
  };

  async function load() {
    const seq = ++listSequence;
    loading.value = true;
    error.value = "";
    try {
      const r: any = await http.get(catalog, {
        params: {
          ...filters.value,
          page: page.value,
          page_size: pageSize.value,
        },
      });
      if (seq !== listSequence) return;
      rows.value = r.items;
      total.value = r.total;
      page.value = r.page;
      testMode.value = r.test_policy_changes_enabled === true;
    } catch (e: any) {
      if (seq === listSequence) {
        error.value = e.message;
        rows.value = [];
        total.value = 0;
      }
    } finally {
      if (seq === listSequence) loading.value = false;
    }
  }

  function search() {
    clearBatch();
    page.value = 1;
    void load();
  }
  function reset() {
    filters.value = {
      q: "",
      target_kind: "",
      status: "",
      access_mode: "",
      availability: "",
    };
    search();
  }

  function pagination(p: any) {
    page.value = p.current;
    pageSize.value = p.pageSize;
    void load();
  }

  async function loadPicker() {
    const seq = ++pickerSequence;
    pickerBusy.value = true;
    pickerError.value = "";
    try {
      const r: any = await http.get(catalog, {
        params: {
          ...pickerFilters.value,
          page: pickerPage.value,
          page_size: 8,
        },
      });
      if (seq === pickerSequence) {
        pickerRows.value = r.items;
        pickerTotal.value = r.total;
        pickerPage.value = r.page;
      }
    } catch (e: any) {
      if (seq === pickerSequence) {
        pickerError.value = e.message;
        pickerRows.value = [];
        pickerTotal.value = 0;
      }
    } finally {
      if (seq === pickerSequence) pickerBusy.value = false;
    }
  }

  function searchPicker() {
    pickerPage.value = 1;
    void loadPicker();
  }
  function openPicker() {
    picker.value = true;
    pickerFilters.value = { q: "", target_kind: "", status: "" };
    searchPicker();
  }

  async function run(fn: () => Promise<void>) {
    if (busy.value) return;
    busy.value = true;
    detailError.value = "";
    try {
      await fn();
    } catch (e: any) {
      detailError.value = e.message;
    } finally {
      busy.value = false;
    }
  }

  function confirmLeave() {
    if (!dirty.value) return Promise.resolve(true);
    return new Promise<boolean>((resolve) =>
      Modal.confirm({
        title: "有尚未保存的修改",
        content: "离开将丢弃本次未保存输入；已保存草稿仍会保留。",
        okText: "放弃输入并离开",
        cancelText: "继续编辑",
        onOk: () => resolve(true),
        onCancel: () => resolve(false),
      }),
    );
  }

  async function close() {
    if (busy.value) return;
    if (await confirmLeave()) {
      detailSequence++;
      selected.value = null;
    }
  }

  async function edit(row: any, tab = "edit") {
    if (!(await confirmLeave())) return;
    const seq = ++detailSequence;
    selected.value = row;
    draft.value = {};
    detailLoading.value = true;
    detailError.value = "";
    activeTab.value = tab;
    preview.value = null;
    stale.value = null;
    history.value = [];
    baseline.value = "";
    try {
      let offer = row;
      if (!offer.id) {
        if (!canEdit.value)
          throw Error("此内容尚未配置策略，请联系具有草稿编辑权限的管理员。");
        offer = await http.post(base, {
          target_kind: row.target_kind,
          target_id: row.target_id,
        });
      }
      const r: any = await http.get(`${base}${offer.id}/draft/`);
      if (seq !== detailSequence) return;
      selected.value = {
        ...row,
        ...r.offer,
        title: row.title || r.offer?.title,
      };
      stale.value = r.stale_body;
      draft.value = r.draft ?? policyFromOffer(r.offer ?? offer);
      draftHash.value = r.draft_hash ?? null;
      bundleOptions.value = r.bundle_options || [];
      baseline.value = JSON.stringify(normalizePolicy(draft.value));
      savedBody.value = r.draft ? baseline.value : null;
      if (tab === "history") await loadHistory();
    } catch (e: any) {
      if (seq === detailSequence) detailError.value = e.message;
    } finally {
      if (seq === detailSequence) detailLoading.value = false;
    }
  }

  async function choose(row: any) {
    picker.value = false;
    await edit(row);
  }

  async function loadHistory() {
    if (!selected.value?.id) return;
    const id = selected.value.id;
    try {
      const r: any = await http.get(`${base}${id}/history/`);
      if (selected.value?.id === id) history.value = r.items;
    } catch (e: any) {
      detailError.value = e.message;
    }
  }

  async function save() {
    if (!canEdit.value || busy.value) return;
    try {
      await policyForm.value?.validate();
    } catch {
      return;
    }
    await run(async () => {
      const r: any = await http.patch(`${base}${selected.value.id}/draft/`, {
        ...normalizePolicy(draft.value),
        expected_draft_hash: draftHash.value,
      });
      draft.value = r.draft;
      draftHash.value = r.draft_hash;
      baseline.value = JSON.stringify(normalizePolicy(draft.value));
      savedBody.value = baseline.value;
      stale.value = null;
      preview.value = null;
      message.success("草稿已保存，线上策略尚未变化");
      await load();
    });
  }

  async function inspect() {
    if (unsaved.value || busy.value) return;
    await run(async () => {
      const r: any = await http.post(
        `${base}${selected.value.id}/publish-preview/`,
      );
      if (r.draft_hash !== draftHash.value) {
        throw Error("草稿已被其他操作员修改，请重新加载后检查。");
      }
      preview.value = r;
    });
  }

  async function publish() {
    if (!canPublish.value || unsaved.value || !preview.value?.can_publish)
      return;
    await run(async () => {
      const title = selected.value.title;
      const r: any = await http.post(`${base}${selected.value.id}/publish/`, {
        expected_draft_hash: preview.value.draft_hash,
      });
      notice.value = `「${title}」策略 v${r.revision} 已发布 · ${formatDate(r.published_at)}`;
      baseline.value = JSON.stringify(normalizePolicy(draft.value));
      selected.value = null;
      preview.value = null;
      await load();
    });
  }

  async function discard() {
    await run(async () => {
      await http.delete(`${base}${selected.value.id}/draft/`, {
        data: { expected_draft_hash: draftHash.value },
      });
      baseline.value = JSON.stringify(normalizePolicy(draft.value));
      selected.value = null;
      message.success("草稿已放弃，线上策略保持原样");
      await load();
    });
  }

  async function reloadDetail() {
    const row = selected.value;
    if (await confirmLeave()) {
      baseline.value = JSON.stringify(normalizePolicy(draft.value));
      await edit(row);
    }
  }

  async function loadBundles(q = "", more = false) {
    if (more && bundleBusy.value) return;
    bundleQuery.value = q;
    if (!more) bundlePage.value = 1;
    else bundlePage.value++;
    const seq = ++bundleSequence;
    bundleBusy.value = true;
    try {
      const r: any = await http.get(catalog, {
        params: {
          q,
          target_kind: "sticker_library",
          availability: "available",
          page: bundlePage.value,
          page_size: 20,
        },
      });
      if (seq !== bundleSequence) return;
      bundleTotal.value = r.total;
      const choices = r.items
        .filter((x: any) => x.id && x.revision > 0)
        .map((x: any) => ({ value: x.target_id, label: x.title }));
      const retained = bundleOptions.value.filter((x) =>
        bundleIds.value.includes(x.value),
      );
      bundleOptions.value = [
        ...new Map(
          [...(more ? bundleOptions.value : retained), ...choices].map((x) => [
            x.value,
            x,
          ]),
        ).values(),
      ];
    } catch (e: any) {
      detailError.value = e.message;
    } finally {
      if (seq === bundleSequence) bundleBusy.value = false;
    }
  }

  function beforeUnload(e: BeforeUnloadEvent) {
    if (dirty.value || batchOpen.value) {
      e.preventDefault();
      e.returnValue = "";
    }
  }

  async function fromRoute() {
    if (
      route?.path !== "/billing" ||
      !route.query.target_id ||
      !route.query.target_kind
    )
      return;
    try {
      const r: any = await http.get(catalog, {
        params: {
          q: String(route.query.target_id),
          target_kind: String(route.query.target_kind),
        },
      });
      if (r.items[0]) await edit(r.items[0]);
      else message.warning("未找到可配置的公共内容");
    } catch (e: any) {
      error.value = e.message;
    }
  }

  async function leavePage() {
    if (busy.value || batchBusy.value) return false;
    if (batchOpen.value) {
      message.info("请先完成或关闭批量配置窗口");
      return false;
    }
    const allowed = await confirmLeave();
    if (allowed) {
      detailSequence++;
      selected.value = null;
    }
    return allowed;
  }

  onBeforeRouteLeave(leavePage);
  onBeforeRouteUpdate(leavePage);

  watch(
    () => route?.fullPath,
    () => {
      void fromRoute();
    },
  );

  onMounted(() => {
    void load();
    void fromRoute();
    window.addEventListener("beforeunload", beforeUnload);
    window.addEventListener("resize", updateViewport);
  });

  onBeforeUnmount(() => {
    listSequence++;
    detailSequence++;
    pickerSequence++;
    bundleSequence++;
    window.removeEventListener("beforeunload", beforeUnload);
    window.removeEventListener("resize", updateViewport);
  });
  return {
    policyForm,
    kinds,
    modes,
    kindLabel,
    policyLabel,
    formatDate,
    rights,
    auth,
    router,
    canEdit,
    canPublish,
    rows,
    total,
    page,
    pageSize,
    loading,
    error,
    testMode,
    notice,
    filters,
    selected,
    draft,
    savedBody,
    draftHash,
    preview,
    stale,
    busy,
    detailLoading,
    detailError,
    activeTab,
    history,
    dirty,
    unsaved,
    diamond,
    bundleOptions,
    bundleQuery,
    bundlePage,
    bundleTotal,
    bundleBusy,
    bundleName,
    bundleIds,
    picker,
    pickerRows,
    pickerTotal,
    pickerPage,
    pickerBusy,
    pickerError,
    pickerFilters,
    viewportWidth,
    columns,
    batchOpen,
    batchBusy,
    batchRows,
    rowKey,
    selectedKeys,
    selectRows,
    toggleRow,
    clearBatch,
    batchSaved,
    rules,
    load,
    search,
    reset,
    pagination,
    loadPicker,
    searchPicker,
    openPicker,
    close,
    edit,
    choose,
    loadHistory,
    save,
    inspect,
    publish,
    discard,
    reloadDetail,
    loadBundles,
  };
}
