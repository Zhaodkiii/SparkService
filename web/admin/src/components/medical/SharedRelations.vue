<template>
  <a-alert v-if="failed" type="error" message="加载共享关系失败">
    <template #action><a-button @click="load(page)">重试</a-button></template>
  </a-alert>
  <a-table
    :data-source="rows"
    row-key="binding_id"
    size="small"
    :loading="loading"
    :pagination="false"
  >
    <a-table-column
      v-if="history"
      title="用户 ID"
      data-index="user_id"
      :width="90"
    />
    <a-table-column title="用户" data-index="username" />
    <a-table-column v-if="history" title="邮箱" data-index="email" />
    <a-table-column title="成员关系" data-index="relationship_label" />
    <a-table-column title="权限" data-index="role_label" />
    <a-table-column title="状态" data-index="status_label" />
    <a-table-column v-if="history" title="绑定时间" key="created_at">
      <template #default="{ record }">{{
        formatDateTime(record.created_at)
      }}</template>
    </a-table-column>
  </a-table>
  <a-pagination
    v-if="total > size"
    :current="page"
    :page-size="size"
    :total="total"
    :show-size-changer="false"
    @change="load"
  />
</template>
<script setup lang="ts">
import { ref, watch } from "vue";
import { useLatestRequest } from "../../composables/useLatestRequest";
import {
  fetchMedicalDataSharedRelations,
  type MedicalDataSharedRelation,
} from "../../api/modules/medicalData";
import { formatDateTime } from "../../utils/datetime";
const props = defineProps<{
  userId: number;
  memberId: number;
  history?: boolean;
}>();
const rows = ref<MedicalDataSharedRelation[]>([]);
const page = ref(1),
  total = ref(0),
  size = 20,
  failed = ref(false);
const { run, loading } = useLatestRequest();
function load(next: number) {
  failed.value = false;
  page.value = next;
  return run(
    () =>
      fetchMedicalDataSharedRelations(
        props.userId,
        props.memberId,
        props.history,
        { params: { page: next, page_size: size } },
      ),
    (data) => {
      rows.value = data.items;
      page.value = data.pagination?.page ?? next;
      total.value = data.pagination?.total ?? rows.value.length;
    },
    () => {
      rows.value = [];
      failed.value = true;
    },
  );
}
watch(
  () => [props.userId, props.memberId, props.history],
  () => {
    rows.value = [];
    total.value = 0;
    load(1);
  },
  { immediate: true },
);
</script>
