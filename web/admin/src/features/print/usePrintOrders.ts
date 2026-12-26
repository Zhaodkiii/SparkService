import { endpoints } from "../../api/endpoints";
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "ant-design-vue";
import http, { ApiError } from "../../api/http";
import {
  type Order,
  type Shipment,
  states,
  actions,
  label,
  money,
  date,
  status,
  color,
  errorText,
} from "../../components/print/types";
export function usePrintOrders() {
  const base = endpoints.print;

  const route = useRoute(),
    router = useRouter();

  const tabPath = route.fullPath;

  function openFinance() {
    if (order.value)
      void router.push({
        path: "/print-payments",
        query: { section: "transactions", q: order.value.id },
      });
  }

  watch(
    () => route.query.order,
    (value) => {
      if (route.fullPath === tabPath && typeof value === "string")
        openOrder(value);
    },
  );

  const orders = ref<Order[]>([]),
    order = ref<Order>(),
    selectedID = ref(""),
    search = ref(""),
    state = ref(""),
    offset = ref(0),
    total = ref(0),
    counts = ref<Record<string, number>>({});

  const pageError = ref(""),
    detailError = ref(""),
    actionError = ref(""),
    listBusy = ref(false),
    detailBusy = ref(false),
    actionBusy = ref(false),
    fileBusy = ref(false),
    productsOpen = ref(false),
    detailTab = ref("production");

  const queues = [
    { key: "awaiting_review", name: "待审核", hint: "检查外壳与内页" },
    { key: "queued", name: "待制作", hint: "下载后开始制作" },
    { key: "producing", name: "制作中", hint: "完成后逐项质检" },
    { key: "ready_to_ship", name: "待发货", hint: "核对收件与物流" },
    { key: "after_sale", name: "售后待办", hint: "及时回应用户" },
    { key: "exception", name: "异常订单", hint: "重提、暂停或失败" },
  ];

  const columns = [
    { title: "作品 / 订单号", key: "book", width: 240 },
    { title: "规格与份数", key: "spec", width: 230 },
    { title: "费用", key: "amount", width: 100 },
    { title: "状态", key: "status", width: 140 },
    { title: "当前阶段 / 下单时间", key: "date", width: 215 },
    { title: "处理", key: "action", width: 110 },
  ];

  function elapsed(s: string) {
    const h = Math.max(0, Math.floor((Date.now() - Date.parse(s)) / 3600000));
    return h < 1
      ? "本阶段不足 1 小时"
      : h < 24
        ? `本阶段 ${h} 小时`
        : `本阶段 ${Math.floor(h / 24)} 天 ${h % 24} 小时`;
  }

  let listSequence = 0,
    detailSequence = 0;

  async function loadList() {
    const seq = ++listSequence;
    listBusy.value = true;
    try {
      const data = (await http.get(base + "orders/", {
        params: {
          offset: offset.value,
          state: state.value,
          search: search.value,
        },
      })) as unknown as {
        results: Order[];
        total: number;
        counts: Record<string, number>;
      };
      if (seq !== listSequence) return;
      orders.value = data.results;
      total.value = data.total;
      counts.value = data.counts;
      pageError.value = "";
    } catch (e) {
      if (seq === listSequence) pageError.value = errorText(e);
    } finally {
      if (seq === listSequence) listBusy.value = false;
    }
  }

  function filter(value: string) {
    state.value = value;
    offset.value = 0;
    void loadList();
  }

  function changePage(p: number) {
    offset.value = (p - 1) * 30;
    void loadList();
  }

  async function loadDetail(force = false) {
    if (actionBusy.value && !force) return;
    const id = selectedID.value;
    if (!id) return;
    const seq = ++detailSequence;
    detailBusy.value = true;
    try {
      const value = (await http.get(
        base + `orders/${id}/`,
      )) as unknown as Order;
      if (seq !== detailSequence || id !== selectedID.value) return;
      if (
        order.value?.production_id !== value.production_id ||
        !value.can_download
      )
        clearFiles();
      order.value = value;
      detailError.value = "";
    } catch (e) {
      if (seq === detailSequence) detailError.value = errorText(e);
    } finally {
      if (seq === detailSequence) detailBusy.value = false;
    }
  }

  function openOrder(id: string) {
    selectedID.value = id;
    order.value = undefined;
    detailError.value = "";
    detailTab.value = "production";
    clearFiles();
    void loadDetail();
  }

  function closeOrder() {
    if (actionBusy.value) return;
    selectedID.value = "";
    order.value = undefined;
    detailSequence++;
    detailBusy.value = false;
    clearFiles();
  }

  async function refreshAll() {
    await Promise.allSettled([loadList(), loadDetail()]);
  }

  const primaryAction = computed(
    () =>
      ["approve", "start", "finish", "ship", "resume"].find((a) =>
        order.value?.allowed_actions.includes(a),
      ) || "",
  );

  const saleActions = computed(
    () =>
      order.value?.allowed_actions.filter((a) =>
        ["accept_after_sale", "resolve_after_sale"].includes(a),
      ) || [],
  );

  const deliveryActions = computed(
    () =>
      order.value?.allowed_actions.filter((a) =>
        ["reship", "complete"].includes(a),
      ) || [],
  );

  const secondaryActions = computed(
    () =>
      order.value?.allowed_actions.filter(
        (a) =>
          a !== primaryAction.value &&
          ![
            "accept_after_sale",
            "resolve_after_sale",
            "refresh_refund",
            "correct_shipment",
            "reship",
            "complete",
          ].includes(a),
      ) || [],
  );

  const actionOpen = ref(false),
    currentAction = ref(""),
    actionMessage = ref(""),
    checked = ref<string[]>([]),
    carrier = ref(""),
    tracking = ref(""),
    addressConfirmed = ref(false),
    shipmentID = ref<number>();

  let actionKey = "",
    actionRevision = 0,
    actionProduction = "";

  const actionChecks = computed(
    () => order.value?.checklists[currentAction.value] || {},
  );

  const isShipping = computed(() =>
    ["ship", "reship", "correct_shipment"].includes(currentAction.value),
  );

  const needsNote = computed(() =>
    [
      "needs_revision",
      "refund",
      "pause",
      "resume",
      "reprint",
      "reship",
      "correct_shipment",
      "complete",
      "resolve_after_sale",
    ].includes(currentAction.value),
  );

  const trackingValid = computed(() =>
    /^[A-Za-z0-9-]{5,80}$/.test(tracking.value.trim()),
  );

  const actionValid = computed(
    () =>
      !!order.value?.allowed_actions.includes(currentAction.value) &&
      (!needsNote.value || !!actionMessage.value.trim()) &&
      (!isShipping.value ||
        (!!carrier.value.trim() &&
          trackingValid.value &&
          addressConfirmed.value)) &&
      Object.keys(actionChecks.value).every((k) => checked.value.includes(k)),
  );

  function prepareAction(a: string, s?: Shipment) {
    if (!order.value || actionBusy.value) return;
    currentAction.value = a;
    actionKey = crypto.randomUUID();
    actionRevision = order.value.revision;
    actionProduction = order.value.production_id;
    actionMessage.value = "";
    checked.value = [];
    carrier.value = s?.carrier || "";
    tracking.value = s?.tracking_number || "";
    shipmentID.value = s?.id;
    addressConfirmed.value = false;
    actionError.value = "";
    actionOpen.value = true;
  }

  async function submitAction() {
    if (!order.value || !actionValid.value || actionBusy.value) return;
    actionBusy.value = true;
    detailSequence++;
    detailBusy.value = false;
    actionError.value = "";
    try {
      order.value = (await http.post(base + `orders/${order.value.id}/`, {
        key: actionKey,
        revision: actionRevision,
        production_id: actionProduction,
        action: currentAction.value,
        message: actionMessage.value.trim(),
        checklist: checked.value,
        carrier: carrier.value.trim(),
        tracking_number: tracking.value.trim(),
        address_confirmed: addressConfirmed.value,
        shipment_id: shipmentID.value,
      })) as unknown as Order;
      actionOpen.value = false;
      clearFiles();
      message.success("订单已更新");
      await loadList();
    } catch (e) {
      actionError.value = errorText(e);
      if (e instanceof ApiError && e.status === 409) {
        await loadDetail(true);
        actionRevision = order.value?.revision || 0;
        actionProduction = order.value?.production_id || "";
        actionKey = crypto.randomUUID();
        checked.value = [];
        addressConfirmed.value = false;
        actionError.value += "；已刷新详情，请重新核对后提交";
      } else if (e instanceof ApiError && e.status && e.status < 500) {
        actionKey = crypto.randomUUID();
      } else {
        await loadDetail(true);
        actionOpen.value = false;
        detailError.value =
          "请求结果暂不明确，已尝试刷新订单。请核对操作记录和物流记录后再决定是否重试。";
      }
    } finally {
      actionBusy.value = false;
    }
  }

  interface DownloadLinks {
    production_id: string;
    expires_at: string;
    files: Record<string, string>;
  }

  let links: DownloadLinks | undefined;

  const previewURL = ref(""),
    previewRole = ref("cover");

  function clearFiles() {
    links = undefined;
    previewURL.value = "";
  }

  async function getFiles(force = false) {
    if (!order.value?.can_download) throw new Error("此订单当前不可下载");
    const id = order.value.id,
      production = order.value.production_id;
    if (
      !force &&
      links?.production_id === production &&
      Date.parse(links.expires_at) > Date.now() + 15000
    )
      return links;
    const value = (await http.post(
      base + `orders/${id}/downloads/`,
    )) as unknown as DownloadLinks;
    if (
      selectedID.value !== id ||
      order.value?.production_id !== production ||
      !order.value.can_download
    )
      throw new Error("订单已切换，请重新操作");
    links = value;
    return value;
  }

  async function preview(role: string, force = false) {
    if (fileBusy.value) return;
    fileBusy.value = true;
    detailError.value = "";
    try {
      const value = await getFiles(force);
      previewRole.value = role;
      previewURL.value = value.files[role] || "";
    } catch (e) {
      detailError.value = errorText(e);
    } finally {
      fileBusy.value = false;
    }
  }

  async function downloadFile(role: string) {
    if (fileBusy.value) return;
    fileBusy.value = true;
    detailError.value = "";
    try {
      const value = await getFiles();
      if (!value.files[role]) throw new Error("文件尚未上传");
      const a = document.createElement("a");
      a.href = value.files[role];
      a.target = "_blank";
      a.rel = "noopener";
      a.click();
    } catch (e) {
      detailError.value = errorText(e);
    } finally {
      fileBusy.value = false;
    }
  }

  function downloadInstructions() {
    const o = order.value;
    if (!o) return;
    const text = [
      `订单：${o.number}`,
      `作品：${o.title}`,
      `尺寸：${o.spec.width_mm} × ${o.spec.height_mm} mm`,
      `纸张：${o.spec.paper}`,
      `装订：${o.spec.binding}`,
      `份数：${o.quantity}`,
      `内页：${o.page_count} 面，每份 ${o.sheets_per_copy} 张纸，${o.spec.duplex ? "双面" : "单面"}印刷`,
      o.cover_page_count
        ? `外壳：单独 PDF，共 ${o.cover_page_count} 面；放在内容页之前。`
        : "无外壳，仅按内页 PDF 页序印制。",
      "内页按阅读顺序；无出血。请核对页序、裁切、装订方向与份数。",
    ].join("\n");
    const url = URL.createObjectURL(
      new Blob([text], { type: "text/plain;charset=utf-8" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = `${o.number}-生产说明.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function copyAddress() {
    if (!order.value) return;
    try {
      const a = order.value.address;
      await navigator.clipboard.writeText(
        `${a.name} ${a.phone}\n${a.region} ${a.detail}`,
      );
      message.success("收货信息已复制");
    } catch {
      detailError.value = "复制失败，请手动选择收货信息复制";
    }
  }

  let timer: ReturnType<typeof setInterval>;

  onMounted(() => {
    void loadList();
    if (typeof route.query.order === "string") openOrder(route.query.order);
    timer = setInterval(() => {
      if (
        route.fullPath !== tabPath ||
        document.hidden ||
        actionBusy.value ||
        actionOpen.value
      )
        return;
      if (!listBusy.value) void loadList();
      if (!detailBusy.value) void loadDetail();
      if (
        previewURL.value &&
        links &&
        Date.parse(links.expires_at) < Date.now() + 45000
      )
        void preview(previewRole.value, true);
    }, 30000);
  });

  onUnmounted(() => {
    clearInterval(timer);
    listSequence++;
    detailSequence++;
  });
  return {
    states,
    actions,
    label,
    money,
    date,
    status,
    color,
    openFinance,
    orders,
    order,
    selectedID,
    search,
    state,
    offset,
    total,
    counts,
    pageError,
    detailError,
    actionError,
    listBusy,
    detailBusy,
    actionBusy,
    fileBusy,
    productsOpen,
    detailTab,
    queues,
    columns,
    elapsed,
    filter,
    changePage,
    loadDetail,
    openOrder,
    closeOrder,
    refreshAll,
    primaryAction,
    saleActions,
    deliveryActions,
    secondaryActions,
    actionOpen,
    currentAction,
    actionMessage,
    checked,
    carrier,
    tracking,
    addressConfirmed,
    actionChecks,
    isShipping,
    needsNote,
    trackingValid,
    actionValid,
    prepareAction,
    submitAction,
    previewURL,
    previewRole,
    preview,
    downloadFile,
    downloadInstructions,
    copyAddress,
  };
}
