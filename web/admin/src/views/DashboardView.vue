<template>
  <a-alert v-if="error" type="error" :message="error" show-icon>
    <template #action><a-button @click="load">重新加载</a-button></template>
  </a-alert>
  <a-spin :spinning="loading">
    <section v-for="section in sections" :key="section.title">
      <h2>{{ section.title }}</h2>
      <a-row :gutter="[16, 16]">
        <a-col
          v-for="[label, value] in section.items"
          :key="label"
          :xs="24"
          :sm="12"
          :lg="8"
        >
          <a-card><a-statistic :title="label" :value="value" /></a-card>
        </a-col>
      </a-row>
    </section>
  </a-spin>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useAuthStore } from "../stores/auth";
import {
  fetchDashboardOverview,
  type DashboardOverview,
} from "../api/modules/dashboard";
const auth = useAuthStore();
const overview = ref<DashboardOverview>();
const error = ref("");
const loading = ref(false);
const sections = computed(() => {
  const d = overview.value;
  const rows: { title: string; items: [string, number][] }[] = [];
  if (!d) return rows;
  rows.push({
    title: "授权范围内的账号",
    items: [
      ["账号总量", d.users.total],
      ["已启用账号", d.users.active],
      ["员工账号", d.users.staff],
    ],
  });
  if (auth.supports("health_dashboard"))
    rows.push({
      title: "健康",
      items: [
        ["聊天线程", d.chat.threads],
        ["聊天消息", d.chat.messages],
        ["医疗病例", d.medical.cases],
      ],
    });
  const travel: [string, number][] = [];
  if (d.travel?.orders != null) travel.push(["印制订单", d.travel.orders]);
  if (d.travel?.pending_refunds != null)
    travel.push(["待处理退款", d.travel.pending_refunds]);
  if (d.travel?.open_tickets != null)
    travel.push(["未关闭工单", d.travel.open_tickets]);
  if (travel.length) rows.push({ title: "旅行", items: travel });
  return rows;
});
async function load() {
  loading.value = true;
  error.value = "";
  try {
    overview.value = await fetchDashboardOverview();
  } catch {
    error.value = "暂时无法获取统计信息";
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>
<style scoped>
section + section {
  margin-top: 24px;
}
h2 {
  font-size: 16px;
  margin-bottom: 12px;
}
</style>
