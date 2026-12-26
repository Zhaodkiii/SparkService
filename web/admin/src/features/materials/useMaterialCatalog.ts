import { endpoints } from "../../api/endpoints";
import { useAuthStore as usePricingAuth } from "../../stores/auth";
import {
  ref,
  reactive,
  onMounted,
  onBeforeUnmount,
  watch,
  computed,
} from "vue";
import { Modal } from "ant-design-vue";
import { useRoute } from "vue-router";
import MaterialProductionSync from "../../views/MaterialProductionSync.vue";
import MaterialLifecyclePanel from "../../views/MaterialLifecyclePanel.vue";
import { useMaterialUploads } from "./useMaterialUploads";
import dayjs from "dayjs";
import http from "../../api/http";
import { readUploads, forgetUpload } from "./materialUploadTasks";
export function useMaterialCatalog() {
  const pricingAuth = usePricingAuth();

  const route = useRoute();

  const fixedType =
    typeof route?.meta?.fixedMaterialType === "string"
      ? route.meta.fixedMaterialType
      : "";

  const lifecycle = ref<InstanceType<typeof MaterialLifecyclePanel>>();

  const productionSync = ref<InstanceType<typeof MaterialProductionSync>>();

  const syncOptions = ref<any>({ can_sync: false, enabled: false });

  const base = endpoints.materials;

  const libraries = ref<any[]>([]),
    materials = ref<any[]>([]),
    logs = ref<any[]>([]),
    versions = ref<any[]>([]),
    categories = ref<any[]>([]);

  const filterType = ref(fixedType),
    filterOrigin = ref(""),
    filterState = ref("");

  const filteredLibraries = computed(() =>
    libraries.value.filter(
      (l) =>
        (!filterType.value || l.type === filterType.value) &&
        (!filterOrigin.value || l.origin_type === filterOrigin.value) &&
        (!filterState.value ||
          (l.publication_state ||
            (l.version === 0
              ? "draft"
              : l.active
                ? "published"
                : "withdrawn")) === filterState.value),
    ),
  );

  const libraryPage = ref(1),
    libraryTotal = ref(0),
    materialPage = ref(1),
    materialTotal = ref(0),
    materialsLoading = ref(false);
  let materialRequest = 0;

  const permissions = reactive({
    can_edit: true,
    can_publish: true,
    can_takedown: true,
    can_delete: false,
    can_link: false,
  });
  const accountID = ref<string>("");

  const creatingBusy = ref(false),
    templatesLoading = ref(false),
    templateOptions = ref<any[]>([]),
    usageOpen = ref(false),
    usageRows = ref<any[]>([]),
    usageNote = ref("");
  let templateRequest = 0;

  const loading = ref(false),
    saving = ref(false),
    error = ref(""),
    query = ref(""),
    materialQuery = ref(""),
    tab = ref("packs");

  const selected = ref<any>(null),
    draft = ref<any>(null),
    revision = ref(0),
    baseVersion = ref(0),
    dirty = ref(false),
    images = ref<Record<string, any>>({}),
    itemIndex = ref<Record<number, any>>({});

  const creating = ref(false),
    newTitle = ref(""),
    newType = ref(fixedType || "sticker"),
    newTemplate = ref(""),
    picking = ref(false),
    preview = ref(false),
    showHistory = ref(false),
    historyLibrary = ref<any>(null),
    dragIndex = ref(-1),
    editingMaterial = ref<any>(null),
    editingCategory = ref("");

  const replacementUpload = ref<any>(null);

  const uploads = ref<any[]>([]);

  const uploadStateLabel = (state: string) =>
    ({
      queued: "等待处理",
      processing: "本地处理",
      uploading: "直传 OSS 中",
      confirming: "确认文件中",
      verified: "已确认",
      failed: "待处理",
    })[state] || state;

  function discardUpload(task: any) {
    forgetUpload(accountID.value, task.uploadID);
    uploads.value = uploads.value.filter((t) => t !== task);
  }

  function uploadInContent(task: any, content: any) {
    return task.attachedRevision
      ? content.items.some((i: any) => i.revision === task.attachedRevision)
      : task.attachedResource &&
          (content.cover === task.attachedResource ||
            content.previews.includes(task.attachedResource));
  }

  let disposed = false;
  let publishKey = "";
  let editSession = 0;
  let listRequest = 0;
  let autoSaveTimer: ReturnType<typeof setTimeout> | undefined;
  const selectedItems = ref<number[]>([]),
    batchCategory = ref("");

  const dictionaryTarget = ref("categories"),
    dictionaryRows = ref<any[]>([]),
    dictionaryEdit = ref<any>(null);

  const columns = [
    { title: "素材包", key: "summary", width: 290 },
    { title: "有效 / 总数", key: "count", width: 100 },
    { title: "发布状态", key: "state", width: 140 },
    { title: "客户端展示", key: "display", width: 170 },
    { title: "推荐顺序", key: "sort", width: 110 },
    { title: "生产同步", key: "production_sync", width: 150 },
    { title: "更新信息", key: "updated", width: 130 },
    { title: "操作", key: "actions", width: 180 },
  ];

  const placementEdit = ref<any>(null);

  async function savePlacement() {
    const lib = placementEdit.value;
    try {
      await http.patch(base + `libraries/${lib.id}/placement/`, {
        expected_state_revision: lib.state_revision,
        featured: lib.featured,
        sort_order: lib.sort_order,
        new_until: lib.new_until || null,
      });
      placementEdit.value = null;
      await load();
      notice.value = "展示设置已保存";
    } catch (e) {
      fail(e);
    }
  }

  const draftSavedAt = ref<number>();

  const uploadUnavailableReason = ref("");

  const notice = ref(""),
    uploadEnabled = ref<boolean | undefined>(),
    latestItems = ref<any[]>([]),
    bindings = ref<any[]>([]);

  const latestFor = (item: any) =>
    latestItems.value.find((m) => m.id === itemIndex.value[item.revision]?.id);

  const outdatedCount = computed(
    () =>
      draft.value?.items.filter((i: any) => latestFor(i)?.revision > i.revision)
        .length || 0,
  );

  function updateItem(item: any) {
    const oldRevision = item.revision;
    const latest = latestFor(item);
    if (!latest || latest.revision <= item.revision) return;
    itemIndex.value[latest.revision] = latest;
    item.revision = latest.revision;
    selectedItems.value = selectedItems.value.map((id) =>
      id === oldRevision ? latest.revision : id,
    );
    dirty.value = true;
  }

  function updateAllItems() {
    draft.value.items.forEach(updateItem);
  }

  const publishIssues = computed(() => {
    if (!draft.value) return [];
    const issues = [];
    if (!draft.value.cover) issues.push("添加封面");
    if (!draft.value.previews?.length) issues.push("添加展示图");
    if (!draft.value.items?.length) issues.push("添加素材");
    if (uploads.value.some((u) => u.state === "failed"))
      issues.push("重试或放弃失败文件");
    if (uploads.value.some((u) => !["verified", "failed"].includes(u.state)))
      issues.push("等待图片处理与上传确认完成");
    return issues;
  });

  const categoryOptions = computed(() =>
    categories.value
      .filter(
        (c) =>
          !selected.value ||
          (c.kind === "background") === (selected.value.type === "background"),
      )
      .flatMap((c) =>
        c.subcategories.map((s: any) => ({
          value: c.kind + "/" + s.id,
          label: c.title + " / " + s.title,
        })),
      ),
  );

  function fail(e: any) {
    error.value =
      typeof e.message === "string" ? e.message : "请求失败，请重试";
  }

  async function load(page = libraryPage.value) {
    const token = ++listRequest;
    loading.value = true;
    try {
      const result: any = await http.get(base + "libraries/", {
        params: {
          q: query.value,
          paged: 1,
          page,
          page_size: 20,
          type: filterType.value || undefined,
          origin: filterOrigin.value || undefined,
          state: filterState.value || undefined,
        },
      });
      if (token === listRequest) {
        libraries.value = Array.isArray(result) ? result : result.items;
        libraryPage.value = Array.isArray(result) ? page : result.page;
        libraryTotal.value = Array.isArray(result)
          ? result.length
          : result.total;
        error.value = "";
      }
    } catch (e) {
      if (token === listRequest) fail(e);
    } finally {
      if (token === listRequest) loading.value = false;
    }
  }

  async function openCreate() {
    error.value = "";
    creating.value = true;
    await searchTemplates("");
  }

  async function searchTemplates(q: string) {
    const token = ++templateRequest;
    templatesLoading.value = true;
    try {
      const result: any = await http.get(base + "templates/", {
        params: { q, type: newType.value, paged: 1, page_size: 100 },
      });
      if (token === templateRequest)
        templateOptions.value = (
          Array.isArray(result) ? result : result.items
        ).map((t: any) => ({
          value: t.id,
          label: `${t.title} · ${t.series || ""} · ${t.version ? "v" + t.version : "尚未发布"}`,
        }));
    } catch (e) {
      if (token === templateRequest) fail(e);
    } finally {
      if (token === templateRequest) templatesLoading.value = false;
    }
  }

  async function create() {
    if (!newTitle.value.trim()) {
      error.value = "请输入素材包名称";
      return;
    }
    if (creatingBusy.value) return;
    creatingBusy.value = true;
    try {
      const created: any = await http.post(base + "libraries/", {
        title: newTitle.value,
        type: newType.value,
        template_id: newTemplate.value || null,
      });
      creating.value = false;
      newTitle.value = "";
      newTemplate.value = "";
      await load(1);
      await edit(created);
    } catch (e) {
      fail(e);
    } finally {
      creatingBusy.value = false;
    }
  }

  async function edit(lib: any) {
    try {
      if (!lib) return;
      const token = ++editSession;
      selectedItems.value = [];
      const d: any = await http.get(base + `libraries/${lib.id}/draft/`);
      if (token !== editSession) return;
      error.value = "";
      draftSavedAt.value = undefined;
      selected.value = lib;
      latestItems.value = d.latest_items || [];
      bindings.value = d.bindings || [];
      if (typeof d.uploads_enabled === "boolean")
        uploadEnabled.value = d.uploads_enabled;
      if (d.upload_unavailable_reason)
        uploadUnavailableReason.value = d.upload_unavailable_reason;
      draft.value = d.content;
      revision.value = d.revision;
      baseVersion.value = d.base_version;
      images.value = d.images;
      itemIndex.value = Object.fromEntries(
        d.items.map((i: any) => [i.revision, i]),
      );
      dirty.value = false;
      uploads.value = readUploads(accountID.value)
        .filter((t) => t.libraryID === lib.id)
        .filter((t) => {
          if (uploadInContent(t, d.content)) {
            forgetUpload(accountID.value, t.uploadID);
            return false;
          }
          return true;
        })
        .map((t) => ({
          ...t,
          state: "failed",
          progress: 100,
          error: "文件已直传 OSS，点击重试确认并加入此草稿",
          editSession: token,
        }));
      publishKey = "";
    } catch (e) {
      fail(e);
    }
  }

  function finishEditor() {
    clearTimeout(autoSaveTimer);
    editSession++;
    selected.value = null;
    void load();
  }

  function closeEditor() {
    if (
      dirty.value ||
      uploads.value.some((u) => !["verified", "failed"].includes(u.state))
    ) {
      Modal.confirm({
        title: "草稿尚未保存或上传处理中，确认离开？",
        onOk: finishEditor,
      });
    } else {
      finishEditor();
    }
  }

  async function save() {
    if (!selected.value || saving.value) return;
    const libID = selected.value.id,
      session = editSession;
    error.value = "";
    const content = JSON.parse(JSON.stringify(draft.value));
    const previous = JSON.stringify(content);
    saving.value = true;
    try {
      const d: any = await http.patch(base + `libraries/${libID}/draft/`, {
        expected_draft_revision: revision.value,
        content,
      });
      if (session !== editSession) return;
      revision.value = d.revision;
      draftSavedAt.value = Date.now();
      dirty.value = JSON.stringify(draft.value) !== previous;
      for (const task of uploads.value) {
        if (task.state === "verified" && uploadInContent(task, content))
          forgetUpload(accountID.value, task.uploadID);
      }
      publishKey = "";
    } catch (e) {
      fail(e);
    } finally {
      saving.value = false;
    }
  }

  async function reviewPublish() {
    if (publishIssues.value.length || dirty.value || saving.value) return;
    const session = editSession,
      libID = selected.value.id,
      draftRevision = revision.value;
    saving.value = true;
    try {
      const result: any = await http.post(
        base + `libraries/${libID}/validate/`,
        { expected_draft_revision: draftRevision },
      );
      if (session !== editSession) return;
      Modal.confirm({
        title: `确认发布 ${draft.value.title} v${baseVersion.value + 1}？`,
        content: `包含 ${result.count ?? draft.value.items.length} 张素材。${selected.value.active ? "发布后启用，贴纸馆按展示条件呈现。" : "当前包已下架，发布后仍保持下架。"}历史模板固定引用保持不变。`,
        okText: "确认发布",
        cancelText: "继续编辑",
        onOk: () => {
          if (
            session !== editSession ||
            draftRevision !== revision.value ||
            dirty.value
          ) {
            error.value = "草稿已变化，请重新检查后发布";
            return Promise.reject(new Error("草稿已变化"));
          }
          return publish();
        },
      });
    } catch (e) {
      fail(e);
    } finally {
      saving.value = false;
    }
  }

  async function publish() {
    if (publishIssues.value.length || dirty.value || saving.value) return;
    const lib = { ...selected.value },
      session = editSession;
    saving.value = true;
    try {
      publishKey ||= crypto.randomUUID();
      const result: any = await http.post(
        base + `libraries/${lib.id}/publish/`,
        {
          expected_draft_revision: revision.value,
          expected_version: baseVersion.value,
          idempotency_key: publishKey,
        },
      );
      await load();
      if (session !== editSession) return;
      const updated = libraries.value.find((l) => l.id === lib.id) || {
        ...lib,
        version: result.version,
      };
      notice.value = `v${result.version} 已发布。${lib.active ? "包已启用，可在客户端按展示条件获取。" : "包仍为下架状态，可在列表中上架。"}历史模板绑定保持不变。`;
      await edit(updated);
    } catch (e) {
      fail(e);
      throw e;
    } finally {
      saving.value = false;
    }
  }

  function confirmLibraryAvailability(lib: any) {
    Modal.confirm({
      title: lib.active ? "确认下架素材包？" : "确认上架素材包？",
      content: lib.active
        ? "下架后停止新获取，历史作品保留。"
        : "上架后符合展示条件的素材包将在贴纸馆展示。",
      onOk: () => availability(lib),
    });
  }

  async function availability(lib: any) {
    try {
      await http.post(base + `libraries/${lib.id}/availability/`, {
        expected_state_revision: lib.state_revision,
        active: !lib.active,
      });
      await load();
    } catch (e) {
      fail(e);
    }
  }

  async function loadMaterials(page = materialPage.value) {
    const token = ++materialRequest;
    materialsLoading.value = true;
    try {
      const result: any = await http.get(base + "materials/", {
        params: {
          q: materialQuery.value,
          type: picking.value ? selected.value?.type : undefined,
          active: picking.value ? 1 : undefined,
          paged: 1,
          page,
          page_size: 20,
        },
      });
      if (token === materialRequest) {
        materials.value = Array.isArray(result) ? result : result.items;
        materialPage.value = Array.isArray(result) ? page : result.page;
        materialTotal.value = Array.isArray(result)
          ? result.length
          : result.total;
      }
    } catch (e) {
      if (token === materialRequest) fail(e);
    } finally {
      if (token === materialRequest) materialsLoading.value = false;
    }
  }

  async function showUsage(item: any) {
    error.value = "";
    try {
      const result: any = await http.get(base + `materials/${item.id}/usage/`);
      usageRows.value = result.items;
      usageNote.value = result.note;
      usageOpen.value = true;
      return result;
    } catch (e) {
      fail(e);
      return null;
    }
  }

  async function confirmMaterialAvailability(item: any) {
    const result = await showUsage(item);
    if (!result) return;
    Modal.confirm({
      title: item.active ? "确认全局下架素材？" : "确认恢复素材？",
      content: `涉及 ${result.items.length} 个当前发布包版本或模板固定版本。${result.note}`,
      okText: "确认",
      onOk: () => materialAvailability(item),
    });
  }

  async function showPicker() {
    picking.value = true;
    await loadMaterials(1);
  }

  function addItem(item: any) {
    if (draft.value.items.length >= 500) {
      error.value = "每包最多 500 张素材";
      return;
    }
    if (
      draft.value.items.some(
        (i: any) => itemIndex.value[i.revision]?.id === item.id,
      )
    )
      return;
    itemIndex.value[item.revision] = item;
    draft.value.items.push({ revision: item.revision });
    dirty.value = true;
  }

  function move(i: number, delta: number) {
    const j = i + delta;
    if (j < 0 || j >= draft.value.items.length) return;
    const [item] = draft.value.items.splice(i, 1);
    draft.value.items.splice(j, 0, item);
    dirty.value = true;
  }

  function drop(i: number) {
    if (!permissions.can_edit || saving.value) return;
    if (dragIndex.value >= 0) {
      move(dragIndex.value, i - dragIndex.value);
      dragIndex.value = -1;
    }
  }

  const { uploadFiles, runUpload } = useMaterialUploads({
    error,
    draft,
    selected,
    uploads,
    accountID,
    images,
    itemIndex,
    dirty,
    addItem,
    session: () => editSession,
    disposed: () => disposed,
  });

  async function history(lib: any) {
    historyLibrary.value = lib;
    try {
      versions.value = await http.get(base + `libraries/${lib.id}/versions/`);
      showHistory.value = true;
    } catch (e) {
      fail(e);
    }
  }

  async function restore(version: number) {
    try {
      const d: any = await http.get(
        base + `libraries/${historyLibrary.value.id}/draft/`,
      );
      await http.post(
        base + `libraries/${historyLibrary.value.id}/restore-draft/`,
        { version, expected_draft_revision: d.revision },
      );
      showHistory.value = false;
      await edit(historyLibrary.value);
    } catch (e) {
      fail(e);
    }
  }

  async function loadAudit() {
    try {
      logs.value = await http.get(base + "audit-logs/");
    } catch (e) {
      fail(e);
    }
  }

  function editMaterial(item: any) {
    replacementUpload.value = null;
    editingMaterial.value = JSON.parse(JSON.stringify(item));
    editingCategory.value = item.kind + "/" + item.subcategory;
  }

  async function saveMaterial() {
    if (
      replacementUpload.value &&
      replacementUpload.value.state !== "verified"
    ) {
      error.value = "请等待替换文件上传确认完成";
      return;
    }
    try {
      const m = editingMaterial.value;
      const [kind, subcategory] = editingCategory.value.split("/");
      await http.post(base + `materials/${m.id}/revisions/`, {
        revision: m.revision,
        name: m.name,
        keywords: m.keywords,
        aliases: m.aliases,
        kind,
        subcategory,
        upload_id:
          replacementUpload.value?.state === "verified"
            ? replacementUpload.value.uploadID
            : undefined,
      });
      editingMaterial.value = null;
      await loadMaterials();
    } catch (e) {
      fail(e);
    }
  }

  async function materialAvailability(item: any) {
    try {
      await http.post(base + `materials/${item.id}/availability/`, {
        active: !item.active,
        expected_active: item.active,
      });
      await loadMaterials();
    } catch (e) {
      fail(e);
    }
  }

  async function loadDictionary() {
    try {
      dictionaryRows.value = await http.get(
        base + `${dictionaryTarget.value}/`,
      );
    } catch (e) {
      fail(e);
    }
  }

  async function saveDictionary() {
    try {
      await http.post(
        base + `${dictionaryTarget.value}/`,
        dictionaryEdit.value,
      );
      dictionaryEdit.value = null;
      await loadDictionary();
      categories.value = await http.get(base + "active-categories/");
    } catch (e) {
      fail(e);
    }
  }

  function toggleItem(id: number) {
    selectedItems.value = selectedItems.value.includes(id)
      ? selectedItems.value.filter((i) => i !== id)
      : [...selectedItems.value, id];
  }

  function selectAllItems() {
    selectedItems.value = selectedItems.value.length
      ? []
      : draft.value.items.map((i: any) => i.revision);
  }

  async function applyBatchCategory() {
    const [kind, subcategory] = batchCategory.value.split("/");
    for (const id of [...selectedItems.value]) {
      const m = itemIndex.value[id];
      try {
        const updated: any = await http.post(
          base + `materials/${m.id}/revisions/`,
          { revision: id, kind, subcategory },
        );
        const member = draft.value.items.find((i: any) => i.revision === id);
        if (member) {
          member.revision = updated.revision;
          itemIndex.value[updated.revision] = updated;
          dirty.value = true;
        }
        selectedItems.value = selectedItems.value.filter((i) => i !== id);
      } catch (e) {
        fail(e);
      }
    }
  }

  function reloadDraft() {
    if (dirty.value) {
      Modal.confirm({
        title: "重新加载会放弃未保存的修改，确认继续？",
        onOk: () => edit(selected.value),
      });
    } else void edit(selected.value);
  }

  async function replaceMaterialFile(event: Event) {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const task = reactive({
      file,
      name: file.name,
      purpose:
        editingMaterial.value.kind === "background" ? "background" : "sticker",
      state: "queued",
      error: "",
      progress: 0,
      replacement: true,
    });
    replacementUpload.value = task;
    await runUpload(task);
  }

  function beforeUnload(e: BeforeUnloadEvent) {
    if (
      dirty.value ||
      uploads.value.some((t) => t.running || t.state === "queued")
    ) {
      e.preventDefault();
      e.returnValue = "";
    }
  }

  watch([filterType, filterOrigin, filterState], () => load(1));

  watch(tab, (t) => {
    if (t === "items") loadMaterials();
    if (t === "audit") loadAudit();
    if (t === "dictionary") loadDictionary();
    if (t === "lifecycle") lifecycle.value?.refresh();
  });

  watch(
    draft,
    () => {
      if (!dirty.value || saving.value || !selected.value) return;
      clearTimeout(autoSaveTimer);
      autoSaveTimer = setTimeout(() => {
        if (dirty.value && !saving.value) void save();
      }, 1200);
    },
    { deep: true },
  );

  onMounted(async () => {
    window.addEventListener("beforeunload", beforeUnload);
    await Promise.allSettled([
      load(),
      (async () => {
        try {
          categories.value = await http.get(base + "active-categories/");
        } catch (e) {
          fail(e);
        }
      })(),
      (async () => {
        try {
          const result: any = await http.get(base + "options/");
          if (!Array.isArray(result)) {
            Object.assign(permissions, result);
            uploadEnabled.value = result.uploads_enabled;
            uploadUnavailableReason.value =
              result.upload_unavailable_reason || "";
            accountID.value = String(result.user_id);
          }
        } catch (e) {
          uploadEnabled.value = false;
          fail(e);
        }
      })(),
    ]);
  });

  onBeforeUnmount(() => {
    disposed = true;
    clearTimeout(autoSaveTimer);
    window.removeEventListener("beforeunload", beforeUnload);
  });
  return {
    pricingAuth,
    fixedType,
    lifecycle,
    productionSync,
    syncOptions,
    dayjs,
    materials,
    logs,
    versions,
    categories,
    filterType,
    filterOrigin,
    filterState,
    filteredLibraries,
    libraryPage,
    libraryTotal,
    materialPage,
    materialTotal,
    materialsLoading,
    permissions,
    creatingBusy,
    templatesLoading,
    templateOptions,
    usageOpen,
    usageRows,
    usageNote,
    loading,
    saving,
    error,
    query,
    materialQuery,
    tab,
    selected,
    draft,
    baseVersion,
    dirty,
    images,
    itemIndex,
    creating,
    newTitle,
    newType,
    newTemplate,
    picking,
    preview,
    showHistory,
    dragIndex,
    editingMaterial,
    editingCategory,
    replacementUpload,
    uploads,
    uploadStateLabel,
    discardUpload,
    selectedItems,
    batchCategory,
    dictionaryTarget,
    dictionaryRows,
    dictionaryEdit,
    columns,
    placementEdit,
    savePlacement,
    draftSavedAt,
    uploadUnavailableReason,
    notice,
    uploadEnabled,
    bindings,
    latestFor,
    outdatedCount,
    updateItem,
    updateAllItems,
    publishIssues,
    categoryOptions,
    load,
    openCreate,
    searchTemplates,
    create,
    edit,
    closeEditor,
    save,
    reviewPublish,
    confirmLibraryAvailability,
    loadMaterials,
    showUsage,
    confirmMaterialAvailability,
    showPicker,
    addItem,
    move,
    drop,
    uploadFiles,
    runUpload,
    history,
    restore,
    loadAudit,
    editMaterial,
    saveMaterial,
    loadDictionary,
    saveDictionary,
    toggleItem,
    selectAllItems,
    applyBatchCategory,
    reloadDraft,
    replaceMaterialFile,
  };
}
