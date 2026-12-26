<script setup lang="ts">
import BatchPricingModal from "../components/billing/BatchPricingModal.vue";
import BillingSalesControl from "./BillingSalesControl.vue";
import { useBilling } from "../features/billing/useBilling";
import ContentPicker from "../features/billing/ContentPicker.vue";
import PricingDrawer from "../features/billing/PricingDrawer.vue";
const workspace = useBilling();
const {
  kinds,
  modes,
  kindLabel,
  policyLabel,
  formatDate,
  auth,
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
  preview,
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
  load,
  search,
  reset,
  pagination,
  openPicker,
  edit,
} = workspace;
</script>
<template>
  <section class="billing-page">
    <header class="page-heading">
      <div>
        <div class="eyebrow">内容运营</div>
        <h1>内容定价与使用权益</h1>
        <p>管理模板、贴纸与字体的使用方式。草稿保存后，校验影响再发布。</p>
      </div>
      <a-button v-if="canEdit" type="primary" size="large" @click="openPicker"
        >新增内容策略</a-button
      >
    </header>
    <BillingSalesControl
      @changed="
        preview = null;
        load();
      "
    />
    <div class="related">
      <router-link
        v-if="auth.hasPermission('billing.view_transactions')"
        to="/billing/transactions"
        >交易与异常核查 ↗</router-link
      ><router-link v-if="canPublish" to="/diary-customizations/packages"
        >数字定制套餐 ↗</router-link
      >
    </div>
    <a-alert
      v-if="notice"
      type="success"
      :message="notice"
      show-icon
      closable
      @close="notice = ''"
    />
    <a-alert
      v-if="testMode"
      type="warning"
      message="本地测试配置：允许调整已发布免费 / Pro 范围。此能力不代表生产环境已开放。"
      show-icon
    />
    <a-alert v-if="error" type="error" :message="error" show-icon
      ><template #action
        ><a-button @click="load">重试</a-button></template
      ></a-alert
    >
    <div class="filter-panel">
      <a-input-search
        v-model:value="filters.q"
        class="search"
        enter-button="搜索"
        placeholder="搜索内容名称或完整内容 ID"
        allow-clear
        @search="search"
      />
      <a-select
        v-model:value="filters.target_kind"
        aria-label="筛选内容类型"
        :options="[{ value: '', label: '全部内容类型' }, ...kinds]"
        @change="search"
      />
      <a-select
        v-model:value="filters.status"
        aria-label="筛选策略状态"
        :options="[
          { value: '', label: '全部策略状态' },
          { value: 'unconfigured', label: '待配置' },
          { value: 'draft', label: '有待发布草稿' },
          { value: 'blocked', label: '草稿发布受阻' },
          { value: 'active', label: '已生效，无草稿' },
        ]"
        @change="search"
      />
      <a-select
        v-model:value="filters.access_mode"
        aria-label="筛选使用权益"
        :options="[{ value: '', label: '全部使用权益' }, ...modes]"
        @change="search"
      />
      <a-select
        v-model:value="filters.availability"
        aria-label="筛选内容状态"
        :options="[
          { value: '', label: '全部内容状态' },
          { value: 'available', label: '内容可交付' },
          { value: 'unavailable', label: '内容不可交付' },
        ]"
        @change="search"
      />
      <a-button @click="reset">重置</a-button
      ><a-button :loading="loading" @click="load">刷新</a-button>
    </div>
    <div class="quick-filters" aria-label="常用策略查询">
      <a-radio-group
        v-model:value="filters.status"
        button-style="solid"
        @change="search"
        ><a-radio-button value="">全部内容</a-radio-button
        ><a-radio-button value="unconfigured">待配置</a-radio-button
        ><a-radio-button value="draft">有草稿</a-radio-button
        ><a-radio-button value="blocked"
          >发布受阻</a-radio-button
        ></a-radio-group
      >
    </div>
    <div v-if="canEdit" class="batch-toolbar">
      <div>
        <strong>批量配置</strong
        ><span class="muted"
          >已选择 {{ batchRows.length }} 项 / 最多 100
          项，可跨页选择；更改查询会清空选择。</span
        >
      </div>
      <a-space wrap
        ><a-button :disabled="!batchRows.length" @click="clearBatch"
          >清空选择</a-button
        ><a-button
          type="primary"
          :disabled="!batchRows.length || loading"
          @click="batchOpen = true"
          >批量配置并发布<span v-if="batchRows.length"
            >（{{ batchRows.length }}）</span
          ></a-button
        ></a-space
      >
    </div>
    <div class="list-caption">
      <strong>内容策略</strong
      ><span>共 {{ total }} 项 · 包含尚未配置策略的公共内容</span>
    </div>
    <a-table
      :row-selection="
        canEdit
          ? {
              selectedRowKeys: selectedKeys,
              preserveSelectedRowKeys: true,
              onChange: selectRows,
            }
          : undefined
      "
      class="desktop-table"
      :columns="columns"
      :data-source="rows"
      :row-key="(r: any) => r.target_kind + ':' + r.target_id"
      :loading="loading"
      :scroll="{ x: viewportWidth > 1200 ? 1045 : 820 }"
      :pagination="{
        current: page,
        pageSize,
        total,
        showSizeChanger: true,
        showTotal: (n: number) => `共 ${n} 项`,
      }"
      @change="pagination"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'content'"
          ><div class="content-identity">
            <img
              v-if="record.cover_url"
              :src="record.cover_url"
              alt="内容封面"
            />
            <div v-else class="cover-placeholder">
              {{ record.target_kind === "font" ? "Aa" : "图" }}
            </div>
            <div>
              <strong>{{ record.title }}</strong
              ><small>{{ kindLabel(record.target_kind) }}</small
              ><small class="row-update"
                >{{ record.updated_by || "尚未配置" }} ·
                {{ formatDate(record.updated_at) }}</small
              >
            </div>
          </div>
          <small :class="record.available ? 'muted' : 'warning'">{{
            record.available
              ? "内容可交付"
              : record.content_state === "unpublished"
                ? "内容尚未发布"
                : "内容不可交付"
          }}</small></template
        >
        <template v-else-if="column.key === 'policy'"
          ><a-tag :color="record.revision ? 'blue' : 'default'">{{
            record.revision ? "已生效 · v" + record.revision : "待配置"
          }}</a-tag>
          <p>{{ policyLabel(record) }}</p></template
        >
        <template v-else-if="column.key === 'draft'"
          ><template v-if="record.draft"
            ><a-tag :color="record.blockers?.length ? 'red' : 'orange'">{{
              record.stale_draft
                ? "草稿已过期"
                : record.blockers?.length
                  ? "发布受阻"
                  : "待发布草稿"
            }}</a-tag
            ><small v-if="record.blockers?.length" class="warning">{{
              record.blockers[0].message
            }}</small>
            <p>{{ policyLabel(record) }} → {{ policyLabel(record.draft) }}</p>
            <small v-if="record.draft.change_reason">{{
              record.draft.change_reason
            }}</small></template
          ><span v-else class="muted">暂无待发布变更</span></template
        >
        <template v-else-if="column.key === 'updated'"
          >{{ record.updated_by || "—"
          }}<small>{{ formatDate(record.updated_at) }}</small></template
        >
        <template v-else-if="column.key === 'action'"
          ><div class="row-actions">
            <a-button
              type="link"
              :disabled="!record.id && !canEdit"
              @click="edit(record)"
              >{{
                !canEdit
                  ? "查看策略"
                  : record.draft
                    ? "继续编辑"
                    : record.revision
                      ? "编辑策略"
                      : "配置策略"
              }}</a-button
            ><a-button
              type="link"
              :disabled="!record.revision"
              @click="edit(record, 'history')"
              >版本历史</a-button
            >
          </div></template
        > </template
      ><template #emptyText
        ><a-empty description="没有匹配的内容，试试调整筛选条件。" /></template
    ></a-table>
    <div class="mobile-list">
      <a-spin :spinning="loading"
        ><a-empty v-if="!rows.length" description="没有匹配的内容" />
        <article v-for="r in rows" :key="r.target_id" class="content-card">
          <a-checkbox
            v-if="canEdit"
            :checked="selectedKeys.includes(rowKey(r))"
            :aria-label="'选择 ' + r.title"
            @change="(e: any) => toggleRow(r, e.target.checked)"
            >选择此内容</a-checkbox
          >
          <div class="content-identity">
            <img v-if="r.cover_url" :src="r.cover_url" alt="内容封面" />
            <div v-else class="cover-placeholder">
              {{ r.target_kind === "font" ? "Aa" : "图" }}
            </div>
            <div>
              <strong>{{ r.title }}</strong
              ><small
                >{{ kindLabel(r.target_kind) }} ·
                {{ r.available ? "内容可交付" : "内容不可交付" }}</small
              >
            </div>
          </div>
          <p>
            线上：{{ policyLabel(r) }}
            <a-tag v-if="r.revision">v{{ r.revision }}</a-tag>
          </p>
          <p v-if="r.draft" class="warning">
            {{
              r.stale_draft
                ? "过期草稿"
                : r.blockers?.length
                  ? "发布受阻"
                  : "待发布"
            }}：{{ policyLabel(r.draft) }}
          </p>
          <small
            >{{ r.updated_by || "尚未配置" }} ·
            {{ formatDate(r.updated_at) }}</small
          ><a-space
            ><a-button :disabled="!r.id && !canEdit" @click="edit(r)">{{
              canEdit
                ? r.draft
                  ? "继续编辑"
                  : r.id
                    ? "编辑策略"
                    : "配置策略"
                : "查看策略"
            }}</a-button
            ><a-button :disabled="!r.revision" @click="edit(r, 'history')"
              >版本历史</a-button
            ></a-space
          >
        </article></a-spin
      ><a-pagination
        :current="page"
        :total="total"
        :page-size="pageSize"
        simple
        @change="
          (p: number) => {
            page = p;
            load();
          }
        "
      />
    </div>
    <BatchPricingModal
      :open="batchOpen"
      :items="batchRows"
      :can-publish="canPublish"
      @close="batchOpen = false"
      @saved="batchSaved"
      @busy="batchBusy = $event"
    />
    <ContentPicker :workspace="workspace" />
    <PricingDrawer :workspace="workspace" />
  </section>
</template>
<style scoped src="../features/billing/Billing.css"></style>
