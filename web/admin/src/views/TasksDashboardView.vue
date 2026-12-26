<template>
  <a-alert v-if="data?.summary.history_enabled === false" type="warning" show-icon message="当前结果后端不写入本看板，以下仅为数据库历史，不能代表实时任务。"/>
  <a-card :bordered="false" style="margin-bottom: 16px">
    <a-space wrap>
      <a-select v-model:value="query.window_hours" style="width: 160px" @change="load">
        <a-select-option :value="6">近 6 小时</a-select-option>
        <a-select-option :value="24">近 24 小时</a-select-option>
        <a-select-option :value="72">近 72 小时</a-select-option>
        <a-select-option :value="168">近 7 天</a-select-option>
      </a-select>
      <a-select v-model:value="query.limit" style="width: 140px" @change="load">
        <a-select-option :value="20">最近 20 条</a-select-option>
        <a-select-option :value="50">最近 50 条</a-select-option>
        <a-select-option :value="100">最近 100 条</a-select-option>
      </a-select>
      <a-switch v-model:checked="autoRefresh" checked-children="自动刷新" un-checked-children="手动刷新" />
      <a-button :loading="loading" @click="load">刷新</a-button>
      <span style="color: #999">上次刷新：{{ lastUpdatedText }}</span>
    </a-space>
  </a-card>

  <a-row :gutter="16">
    <a-col :xs="24" :md="12" :xl="6"><a-card title="任务总数">{{ data?.summary.total_recent ?? '-' }}</a-card></a-col>
    <a-col :xs="24" :md="12" :xl="6"><a-card title="失败率">{{ data ? `${data.summary.failure_rate}%` : '-' }}</a-card></a-col>
    <a-col :xs="24" :md="12" :xl="6"><a-card title="运行中（含重试）">{{ data?.summary.running_like ?? '-' }}</a-card></a-col>
    <a-col :xs="24" :md="12" :xl="6"><a-card title="周期任务（启用/总数）">{{ data ? `${data.summary.periodic_enabled}/${data.summary.periodic_total}` : '-' }}</a-card></a-col>
  </a-row>
  <a-card v-if="data?.summary.queues" title="当前积压（所有时间）" style="margin-top:12px">
    <a-space wrap>
      <a-tag>通知待发 {{ data.summary.queues.ready }}</a-tag>
      <a-tag>定时或退避 {{ data.summary.queues.scheduled }}</a-tag>
      <a-tag>处理中 {{ data.summary.queues.processing }}</a-tag>
      <a-tag color="orange">超过 5 分钟未更新 {{ data.summary.queues.stale }}</a-tag>
      <a-tag color="red">队列失败 {{ data.summary.queues.failed }}</a-tag>
      <a-tag color="orange">投递待核对 {{ data.summary.queues.unknown }}</a-tag>
      <a-tag>文件待清理 {{ data.summary.queues.cleanup_due }}</a-tag>
      <a-tag color="red">清理失败 {{ data.summary.queues.cleanup_failed }}</a-tag>
    </a-space>
  </a-card>

  <a-row :gutter="16" style="margin-top: 16px">
    <a-col :xs="24" :md="12">
      <a-card title="通知任务">
        <a-space wrap>
          <a-tag>总数 {{ data?.summary.business_counter.notification.total ?? 0 }}</a-tag>
          <a-tag color="green">成功 {{ data?.summary.business_counter.notification.success ?? 0 }}</a-tag>
          <a-tag color="red">失败 {{ data?.summary.business_counter.notification.failure ?? 0 }}</a-tag>
          <a-tag color="blue">运行中 {{ data?.summary.business_counter.notification.running ?? 0 }}</a-tag>
        </a-space>
      </a-card>
    </a-col>
    <a-col :xs="24" :md="12">
      <a-card title="账户注销任务">
        <a-space wrap>
          <a-tag>总数 {{ data?.summary.business_counter.deactivation.total ?? 0 }}</a-tag>
          <a-tag color="green">成功 {{ data?.summary.business_counter.deactivation.success ?? 0 }}</a-tag>
          <a-tag color="red">失败 {{ data?.summary.business_counter.deactivation.failure ?? 0 }}</a-tag>
          <a-tag color="blue">运行中 {{ data?.summary.business_counter.deactivation.running ?? 0 }}</a-tag>
        </a-space>
      </a-card>
    </a-col>
  </a-row>

  <a-card title="状态分布" style="margin-top: 16px">
    <a-space wrap>
      <a-tag color="green">成功 {{ data?.summary.status_counter.success ?? 0 }}</a-tag>
      <a-tag color="red">失败 {{ data?.summary.status_counter.failure ?? 0 }}</a-tag>
      <a-tag color="gold">排队 {{ data?.summary.status_counter.pending ?? 0 }}</a-tag>
      <a-tag color="blue">执行中 {{ data?.summary.status_counter.started ?? 0 }}</a-tag>
      <a-tag color="orange">重试 {{ data?.summary.status_counter.retry ?? 0 }}</a-tag>
      <a-tag>撤销 {{ data?.summary.status_counter.revoked ?? 0 }}</a-tag>
    </a-space>
  </a-card>

  <a-card title="最近任务" style="margin-top: 16px">
    <template #extra>
      <a-space>
        <a-checkbox v-model:checked="onlyFailure">仅失败</a-checkbox>
      </a-space>
    </template>

    <a-table :data-source="tableRows" :pagination="false" row-key="task_id" :loading="loading" :scroll="{ x: 1100 }">
      <a-table-column title="任务ID" data-index="task_id" :width="260" />
      <a-table-column title="任务名" data-index="task_name" :width="260" />
      <a-table-column title="状态" key="status" :width="110">
        <template #default="{ record }">
          <a-tag :color="statusColor(record.status)">{{ record.status }}</a-tag>
        </template>
      </a-table-column>
      <a-table-column title="完成时间" key="date_done" :width="200">
        <template #default="{ record }">
          {{ formatDateTime(record.date_done) }}
        </template>
      </a-table-column>
      <a-table-column title="异常记录" key="result" :ellipsis="true">
        <template #default="{ record }">
          <span>{{ record.has_traceback ? '有异常记录' : '-' }}</span>
        </template>
      </a-table-column>
      <a-table-column title="操作" key="actions" :width="actionsColWidth" fixed="right">
        <template #default="{ record }">
          <TableHoverActions>
            <a-button size="small" @click="openDetail(record)">详情</a-button>
          </TableHoverActions>
        </template>
      </a-table-column>
    </a-table>
  </a-card>

  <a-drawer v-model:open="detailOpen" title="任务详情" width="760">
    <a-descriptions v-if="activeTask" bordered :column="1" size="small">
      <a-descriptions-item label="任务ID">{{ activeTask.task_id }}</a-descriptions-item>
      <a-descriptions-item label="任务名">{{ activeTask.task_name }}</a-descriptions-item>
      <a-descriptions-item label="状态">
        <a-tag :color="statusColor(activeTask.status)">{{ activeTask.status }}</a-tag>
      </a-descriptions-item>
      <a-descriptions-item label="完成时间">{{ formatDateTime(activeTask.date_done) }}</a-descriptions-item>
    </a-descriptions>

    <a-alert v-if="activeTask?.has_traceback" type="warning" message="存在异常记录，请使用任务 ID 查询受限日志。"/>
  </a-drawer>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { usePolling } from '../composables/usePolling';
import { fetchTaskDashboard, type TaskSummaryResponse } from '../api/modules/tasks';
import TableHoverActions from '../components/TableHoverActions.vue';
import { calcActionsColWidth } from '../utils/tableActionsWidth';
import { formatDateTime } from '../utils/datetime';

const loading = ref(false);
const data = ref<TaskSummaryResponse | null>(null);
const lastUpdatedText = ref('-');
const autoRefresh = ref(true);
const onlyFailure = ref(false);
const detailOpen = ref(false);
const activeTask = ref<TaskSummaryResponse['recent_tasks'][number] | null>(null);

const query = ref({
  window_hours: 24,
  limit: 20,
});

const tableRows = computed(() => {
  const rows = data.value?.recent_tasks || [];
  if (!onlyFailure.value) return rows;
  return rows.filter((r) => r.status === 'FAILURE');
});

const actionsColWidth = computed(() =>
  calcActionsColWidth({
    buttons: 1,
    min: 60,
  }),
);

function statusColor(status: string) {
  if (status === 'SUCCESS') return 'green';
  if (status === 'FAILURE') return 'red';
  if (status === 'STARTED') return 'blue';
  if (status === 'RETRY') return 'orange';
  if (status === 'PENDING') return 'gold';
  return 'default';
}

let generation=0;
async function load() {
  const seq=++generation;
  try {
    loading.value = true;
    const result = await fetchTaskDashboard({...query.value});
    if(seq!==generation)return;
    data.value=result;
    lastUpdatedText.value = formatDateTime(new Date());
  } finally {
    if(seq===generation)loading.value = false;
  }
}

function openDetail(row: TaskSummaryResponse['recent_tasks'][number]) {
  activeTask.value = row;
  detailOpen.value = true;
}

usePolling(autoRefresh, loading, load);
</script>

<style scoped>
.detail-block {
  max-height: 260px;
  overflow: auto;
  padding: 10px;
  background: #f7f7f7;
  border: 1px solid #e8e8e8;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
