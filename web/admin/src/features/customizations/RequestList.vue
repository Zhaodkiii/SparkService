<script setup lang="ts">
import type { useCustomizationWorkspace } from "./useCustomizationWorkspace";
import { statusLabels } from "./domain";
import { formatDate, statusColor } from "./presentation";
const { w } = defineProps<{
  w: ReturnType<typeof useCustomizationWorkspace>;
}>();
import { useAuthStore as usePackageAuth } from "../../stores/auth";
const packageAuth = usePackageAuth();
const buckets = [
  { key: "submitted", title: "待受理" },
  { key: "pending_info", title: "新资料待确认" },
  { key: "revision_requested", title: "待修改" },
  { key: "ready_for_review", title: "待验收交付" },
  { key: "cancellation", title: "取消申请" },
  { key: "overdue", title: "已逾期" },
];
const columns = [
  { title: "主题 / 单号", key: "title", width: 230 },
  { title: "用户", key: "user", width: 140 },
  { title: "状态与待办", key: "status", width: 190 },
  { title: "负责人", key: "assigned", width: 120 },
  { title: "预计交付", key: "due", width: 180 },
  { title: "更新时间", key: "updated", width: 180 },
  { title: "操作", key: "open", width: 120 },
];
function selectTask(key: string) {
  w.task.value = w.task.value === key ? "" : key;
  void w.load(true);
}
function clearFilters() {
  w.q.value = "";
  w.status.value = "";
  w.task.value = "";
  w.assigned.value = undefined;
  void w.load(true);
}
</script>
<template>
  <div class="page-heading">
    <div>
      <h1>专属定制</h1>
      <p>从用户资料到专属手帐，每一次交付都有明确的制作依据。</p>
    </div>
    <a-button :loading="w.listLoading.value" @click="w.load()"
      >刷新列表</a-button
    >
  </div>
  <a-alert
    v-if="w.listError.value"
    :message="w.listError.value"
    type="error"
    show-icon
    closable
    @close="w.listError.value = ''"
  />
  <router-link
    v-if="packageAuth.hasPermission('billing.publish_pricing')"
    to="/diary-customizations/packages"
    style="display: inline-block; margin-bottom: 16px"
    >管理数字定制套餐 →</router-link
  >
  <div class="task-grid">
    <button
      v-for="item in buckets"
      :key="item.key"
      class="task-card"
      :class="{ active: w.task.value === item.key }"
      @click="selectTask(item.key)"
    >
      <span>{{ item.title }}</span
      ><strong>{{ w.summary.value[item.key] ?? 0 }}</strong>
    </button>
  </div>
  <a-form layout="inline" class="filters" @finish="w.load(true)">
    <a-form-item
      ><a-input-search
        v-model:value="w.q.value"
        placeholder="主题 / 单号 / 用户名 / 用户 ID"
        allow-clear
        style="width: 300px"
        @search="w.load(true)"
    /></a-form-item>
    <a-form-item
      ><a-select
        v-model:value="w.status.value"
        style="width: 165px"
        @change="w.load(true)"
        ><a-select-option value="">全部业务状态</a-select-option
        ><a-select-option
          v-for="(label, key) in statusLabels"
          :key="key"
          :value="key"
          >{{ label }}</a-select-option
        ></a-select
      ></a-form-item
    >
    <a-form-item
      ><a-select
        v-model:value="w.assigned.value"
        placeholder="全部负责人"
        allow-clear
        style="width: 160px"
        @change="w.load(true)"
        ><a-select-option
          v-for="o in w.operators.value"
          :key="o.id"
          :value="o.id"
          >{{ o.name }}</a-select-option
        ></a-select
      ></a-form-item
    >
    <a-button @click="clearFilters">重置筛选</a-button>
  </a-form>
  <a-table
    :columns="columns"
    :data-source="w.rows.value"
    :loading="w.listLoading.value"
    row-key="id"
    :pagination="false"
    :scroll="{ x: 1000 }"
  >
    <template #bodyCell="{ column, record }">
      <template v-if="column.key === 'title'"
        ><a @click="w.open(record.id)">{{ record.title || "未命名草稿" }}</a
        ><small class="secondary block">{{ record.number }}</small></template
      >
      <template v-else-if="column.key === 'user'"
        ><span>{{ record.owner_name }}</span
        ><small class="secondary block"
          >用户 {{ record.owner_id }}</small
        ></template
      >
      <template v-else-if="column.key === 'status'"
        ><a-tag :color="statusColor(record.status)">{{
          statusLabels[record.status] || record.status
        }}</a-tag>
        <div class="flags">
          <a-tag
            v-if="
              record.pending_submission && record.status === 'in_production'
            "
            color="orange"
            >新资料待确认</a-tag
          ><a-tag v-if="record.cancellation_requested" color="red"
            >用户申请取消</a-tag
          >
        </div></template
      >
      <template v-else-if="column.key === 'assigned'">{{
        record.assigned_name || "未分配"
      }}</template>
      <template v-else-if="column.key === 'due'"
        ><span :class="{ overdue: record.overdue }">{{
          formatDate(record.due_at)
        }}</span
        ><a-tag v-if="record.overdue" color="red">已逾期</a-tag></template
      >
      <template v-else-if="column.key === 'updated'">{{
        formatDate(record.updated_at)
      }}</template>
      <template v-else-if="column.key === 'open'"
        ><a-button type="link" @click="w.open(record.id)"
          >进入工作台</a-button
        ></template
      >
    </template>
    <template #emptyText
      ><a-empty description="当前筛选下没有定制需求"
    /></template>
  </a-table>
  <div class="pagination">
    <a-button
      :disabled="w.page.value === 1"
      @click="
        w.page.value--;
        w.load();
      "
      >上一页</a-button
    ><span>第 {{ w.page.value }} 页</span
    ><a-button
      :disabled="!w.next.value"
      @click="
        w.page.value++;
        w.load();
      "
      >下一页</a-button
    >
  </div>
</template>
<style scoped src="./requests.css"></style>
