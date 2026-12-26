<template>
  <a-card title="应用与凭证">
    <template #extra><a-button :loading="loading" @click="load">刷新</a-button></template>
    <a-alert type="info" show-icon message="通知渠道由部署配置管理，后台只读。"
      description="仅检查绑定与必填字段，不验证证书有效期、文件可读性或实际投递。短信检查验证码模板、签名和访问凭证，邮件检查发件人、品牌和支持链接。" />
    <div class="filters">
      <a-select v-model:value="bundle" placeholder="全部应用" allow-clear style="min-width: 280px"
        :options="applications.map(app => ({ value: app.bundle_id, label: app.bundle_id }))" />
      <a-checkbox v-model:checked="onlyMissing">仅显示配置不完整的渠道</a-checkbox>
    </div>
    <a-alert v-if="failed" type="error" message="读取应用配置失败，请检查访问权限后刷新。" />
    <a-spin v-else :spinning="loading">
      <a-empty v-if="!loading && !visible.length" description="没有符合条件的渠道" />
      <section v-for="app in visible" :key="app.bundle_id">
        <h3>{{ app.bundle_id }}</h3>
        <p>账号作用域 {{ app.identity_scope }}</p>
        <a-table :data-source="app.bindings" row-key="channel" size="small" :pagination="false" :scroll="{ x: 820 }">
          <a-table-column title="用途">
            <template #default="{ record }">{{ channelNames[record.channel] }}</template>
          </a-table-column>
          <a-table-column title="来源">
            <template #default="{ record }">{{ sources[record.source] }}</template>
          </a-table-column>
          <a-table-column title="凭证别名">
            <template #default="{ record }">{{ record.source === 'explicit' ? record.alias : '—' }}</template>
          </a-table-column>
          <a-table-column title="环境">
            <template #default="{ record }">
              {{ record.channel === 'apns' ? (record.environments.join(' / ') || '—') : '不区分环境' }}
            </template>
          </a-table-column>
          <a-table-column title="配置检查">
            <template #default="{ record }">
              <a-tag :color="record.configured ? 'green' : 'orange'">{{ record.configured ? '字段齐全' : '不完整' }}</a-tag>
              {{ record.missing.join('、') }}
            </template>
          </a-table-column>
        </a-table>
      </section>
    </a-spin>
  </a-card>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { fetchApplications, type ApplicationOverview } from '../api/modules/notifications';

const channelNames: Record<string, string> = { apns: 'APNs 推送', sms: '短信验证码', email: '邮件通知与验证码' };
const sources: Record<string, string> = { legacy: '健康默认配置', explicit: '应用绑定', none: '未绑定' };
const applications = ref<ApplicationOverview[]>([]);
const loading = ref(false);
const failed = ref(false);
const bundle = ref<string>();
const onlyMissing = ref(false);
const visible = computed(() => applications.value
  .filter(app => !bundle.value || app.bundle_id === bundle.value)
  .map(app => ({ ...app, bindings: app.bindings.filter(item => !onlyMissing.value || !item.configured) }))
  .filter(app => app.bindings.length));

async function load() {
  loading.value = true;
  failed.value = false;
  applications.value = [];
  try {
    applications.value = (await fetchApplications()).items;
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>

<style scoped>
.filters { display: flex; align-items: center; flex-wrap: wrap; gap: 16px; margin: 20px 0; }
section + section { margin-top: 24px; }
h3 { margin-bottom: 4px; }
p { color: #596579; }
</style>
