<script setup lang="ts">
import type { useBilling } from "./useBilling";
const props = defineProps<{ workspace: ReturnType<typeof useBilling> }>();
const {
  kinds,
  kindLabel,
  policyLabel,
  picker,
  pickerRows,
  pickerTotal,
  pickerPage,
  pickerBusy,
  pickerError,
  pickerFilters,
  loadPicker,
  searchPicker,
  choose,
} = props.workspace;
</script>
<template>
  <a-modal
    :open="picker"
    title="选择需要配置策略的内容"
    :width="800"
    :footer="null"
    @cancel="picker = false"
  >
    <p class="muted">
      按名称查找并核对内容。已有策略可直接打开；尚未发布的内容也可先保存草稿。
    </p>
    <div class="filter-panel">
      <a-input-search
        v-model:value="pickerFilters.q"
        class="search"
        placeholder="内容名称 / 完整内容 ID"
        allow-clear
        @search="searchPicker"
      /><a-select
        v-model:value="pickerFilters.target_kind"
        aria-label="选择内容类型"
        :options="[{ value: '', label: '全部类型' }, ...kinds]"
        @change="searchPicker"
      /><a-select
        v-model:value="pickerFilters.status"
        :options="[
          { value: '', label: '全部内容' },
          { value: 'unconfigured', label: '仅待配置内容' },
        ]"
        @change="searchPicker"
      />
    </div>
    <a-alert v-if="pickerError" type="error" :message="pickerError" />
    <a-list :data-source="pickerRows" :loading="pickerBusy"
      ><template #renderItem="{ item }"
        ><a-list-item
          ><div class="content-identity">
            <img v-if="item.cover_url" :src="item.cover_url" alt="内容封面" />
            <div v-else class="cover-placeholder">
              {{ item.target_kind === "font" ? "Aa" : "图" }}
            </div>
            <div>
              <strong>{{ item.title }}</strong
              ><small
                >{{ kindLabel(item.target_kind) }} ·
                {{ item.available ? "内容可交付" : "内容尚不可交付" }}</small
              ><small>{{ policyLabel(item) }}</small>
            </div>
          </div>
          <template #actions
            ><a-button type="primary" @click="choose(item)">{{
              item.id ? "查看现有策略" : "选择并配置"
            }}</a-button></template
          ></a-list-item
        ></template
      ></a-list
    >
    <a-pagination
      :current="pickerPage"
      :total="pickerTotal"
      :page-size="8"
      :show-size-changer="false"
      @change="
        (p: number) => {
          pickerPage = p;
          loadPicker();
        }
      "
    />
  </a-modal>
</template>
<style scoped src="./Billing.css"></style>
