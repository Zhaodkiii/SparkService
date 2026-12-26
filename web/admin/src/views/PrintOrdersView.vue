<template>
  <div class="print-console">
    <header class="heading">
      <div>
        <h1>印制订单</h1>
        <p class="muted">从印前审核到交付，处理每一本实物手帐。</p>
      </div>
      <a-space
        ><router-link to="/print-coupons">定向发券</router-link
        ><a-button :loading="listBusy" @click="refreshAll">刷新</a-button
        ><a-button @click="productsOpen = true">印制规格</a-button></a-space
      >
    </header>
    <div class="queue-grid">
      <button
        v-for="item in queues"
        :key="item.key"
        class="queue"
        :class="{ selected: state === item.key }"
        @click="filter(item.key)"
      >
        <span>{{ item.name }}</span
        ><strong>{{ counts[item.key] || 0 }}</strong
        ><small>{{ item.hint }}</small>
      </button>
    </div>
    <a-alert
      v-if="pageError"
      type="error"
      show-icon
      :message="pageError"
      class="gap"
    />
    <section class="orders-panel">
      <div class="filters">
        <a-input-search
          v-model:value="search"
          placeholder="订单号或作品名称"
          @search="filter(state)"
          allow-clear
          style="max-width: 320px"
        /><a-select
          v-model:value="state"
          style="width: 170px"
          @change="filter(state)"
          ><a-select-option value="">全部订单</a-select-option
          ><a-select-option
            v-for="(name, key) in states"
            :key="key"
            :value="key"
            >{{ name }}</a-select-option
          ><a-select-option value="after_sale">售后待办</a-select-option
          ><a-select-option value="exception"
            >异常订单</a-select-option
          ></a-select
        ><span class="muted">共 {{ total }} 单 · 每 30 秒同步</span>
      </div>
      <a-table
        :data-source="orders"
        :columns="columns"
        row-key="id"
        :loading="listBusy"
        :pagination="false"
        :scroll="{ x: 1000 }"
        :locale="{
          emptyText: pageError
            ? '加载失败，请点击刷新重试'
            : state
              ? '当前队列没有订单'
              : '暂无订单，用户提交后会显示在这里',
        }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'book'"
            ><a class="book-title" @click="openOrder(record.id)">{{
              record.title
            }}</a>
            <div class="muted order-number">{{ record.number }}</div>
            <a-tag
              v-if="['open', 'processing'].includes(record.after_sale_state)"
              color="orange"
              >售后{{ label(record.after_sale_state) }}</a-tag
            ></template
          >
          <template v-else-if="column.key === 'spec'"
            ><strong>{{ record.spec.title }} · {{ record.quantity }} 份</strong>
            <div class="muted">
              {{ record.spec.width_mm }} × {{ record.spec.height_mm }} mm
            </div>
            <div class="muted">
              {{ record.page_count }} 面内页 / 每份
              {{ record.sheets_per_copy }} 张纸
            </div></template
          >
          <template v-else-if="column.key === 'amount'"
            >{{
              record.total_fen === 0 ? "免费" : "¥" + money(record.total_fen)
            }}
            <div class="muted">{{ label(record.payment_state) }}</div></template
          >
          <template v-else-if="column.key === 'status'"
            ><a-tag :color="color(record.state)">{{ status(record) }}</a-tag>
            <div v-if="record.state !== 'draft'" class="muted">
              {{ label(record.file_state) }}
            </div>
            <a-tag v-if="record.refund_state === 'exception'" color="red"
              >退款异常</a-tag
            ></template
          >
          <template v-else-if="column.key === 'date'"
            ><div>{{ elapsed(record.stage_started_at) }}</div>
            <div class="muted">
              下单 {{ date(record.created_at) }}
            </div></template
          >
          <template v-else-if="column.key === 'action'"
            ><a-button @click="openOrder(record.id)">{{
              record.state === "awaiting_review"
                ? "去审核"
                : record.state === "ready_to_ship"
                  ? "去发货"
                  : "查看处理"
            }}</a-button></template
          >
        </template>
      </a-table>
      <div class="pagination">
        <a-pagination
          :current="offset / 30 + 1"
          :total="total"
          :page-size="30"
          :show-size-changer="false"
          @change="changePage"
        />
      </div>
    </section>
    <OrderDetails :workspace="workspace" />
    <OrderAction :workspace="workspace" />
    <ProductDrawer :open="productsOpen" @close="productsOpen = false" />
  </div>
</template>
<script setup lang="ts">
import ProductDrawer from "../components/print/ProductDrawer.vue";
import { usePrintOrders } from "../features/print/usePrintOrders";
import OrderDetails from "../features/print/OrderDetails.vue";
import OrderAction from "../features/print/OrderAction.vue";
const workspace = usePrintOrders();
const {
  states,
  label,
  money,
  date,
  status,
  color,
  orders,
  search,
  state,
  offset,
  total,
  counts,
  pageError,
  listBusy,
  productsOpen,
  queues,
  columns,
  elapsed,
  filter,
  changePage,
  openOrder,
  refreshAll,
} = workspace;
</script>
<style scoped src="../features/print/PrintOrders.css"></style>
