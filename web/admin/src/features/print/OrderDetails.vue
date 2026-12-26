<script setup lang="ts">
import type { usePrintOrders } from "./usePrintOrders";
const props = defineProps<{ workspace: ReturnType<typeof usePrintOrders> }>();
const {
  actions,
  label,
  money,
  date,
  status,
  color,
  openFinance,
  order,
  selectedID,
  detailError,
  detailBusy,
  actionBusy,
  fileBusy,
  detailTab,
  elapsed,
  loadDetail,
  closeOrder,
  primaryAction,
  saleActions,
  deliveryActions,
  secondaryActions,
  prepareAction,
  previewURL,
  previewRole,
  preview,
  downloadFile,
  downloadInstructions,
  copyAddress,
} = props.workspace;
</script>
<template>
  <a-drawer
    :open="!!selectedID"
    title="订单处理"
    width="min(1080px, 100vw)"
    @close="closeOrder"
  >
    <template #extra
      ><a-button :loading="detailBusy" @click="loadDetail()"
        >刷新详情</a-button
      ></template
    >
    <a-alert
      v-if="detailError"
      type="error"
      show-icon
      :message="detailError"
      class="gap"
    />
    <a-spin :spinning="detailBusy && !order"
      ><template v-if="order">
        <div class="heading">
          <div>
            <h2>{{ order.title }}</h2>
            <a-typography-text copyable class="muted">{{
              order.number
            }}</a-typography-text>
          </div>
          <a-tag :color="color(order.state)">{{ status(order) }}</a-tag>
        </div>
        <a-alert
          v-if="order.exception_reason"
          type="warning"
          show-icon
          :message="
            order.state === 'needs_revision'
              ? '等待用户修改后重提'
              : '制作已暂停'
          "
          :description="order.exception_reason"
          class="gap"
        />
        <a-alert
          v-if="order.production_error"
          type="error"
          show-icon
          :message="order.production_error"
          class="gap"
        />
        <div v-if="order.after_sale_state" class="service-box">
          <h3>售后 · {{ label(order.after_sale_state) }}</h3>
          <p>{{ order.after_sale_message }}</p>
          <p v-if="order.after_sale_resolution">
            处理结果：{{ order.after_sale_resolution }}
          </p>
          <a-space
            ><a-button
              v-for="a in saleActions"
              :key="a"
              @click="prepareAction(a)"
              >{{ actions[a] }}</a-button
            ></a-space
          >
        </div>
        <div v-if="order.payments?.length" class="service-box">
          <strong>支付与退款</strong>
          <p>
            {{ label(order.payment_state) }} · 退款：{{
              label(order.refund_state) || "无"
            }}
          </p>
          <a-button @click="openFinance">查看关联支付与退款记录</a-button>
        </div>
        <div v-if="order.refund_state" class="service-box">
          <strong
            >退款：{{
              order.refund_state === "exception"
                ? "异常，需要核对"
                : label(order.payment_state)
            }}</strong
          >
          <p>{{ order.refund_reason }}</p>
          <a-button
            v-if="order.allowed_actions.includes('refresh_refund')"
            @click="prepareAction('refresh_refund')"
            >重新核对退款</a-button
          >
        </div>
        <a-tabs v-model:active-key="detailTab">
          <a-tab-pane key="production" tab="生产与审核">
            <a-descriptions bordered :column="2" size="small">
              <a-descriptions-item label="成品规格"
                >{{ order.spec.title }} · {{ order.spec.width_mm }} ×
                {{ order.spec.height_mm }} mm</a-descriptions-item
              ><a-descriptions-item label="印制份数"
                ><strong>{{ order.quantity }} 份</strong></a-descriptions-item
              >
              <a-descriptions-item label="内页"
                >{{ order.page_count }} 面 ·
                {{ order.spec.duplex ? "双面" : "单面" }} · 每份
                {{ order.sheets_per_copy }} 张纸</a-descriptions-item
              ><a-descriptions-item label="外壳">{{
                order.cover_page_count
                  ? `外壳 ${order.cover_page_count} 面`
                  : "未设置外壳，全部按内页顺序印制"
              }}</a-descriptions-item>
              <a-descriptions-item label="纸张">{{
                order.spec.paper
              }}</a-descriptions-item
              ><a-descriptions-item label="装订">{{
                order.spec.binding
              }}</a-descriptions-item>
              <a-descriptions-item label="交付方式"
                >无出血 · 内页按阅读顺序</a-descriptions-item
              ><a-descriptions-item label="制作周期">{{
                order.spec.lead_time || "未设置"
              }}</a-descriptions-item>
            </a-descriptions>
            <div class="heading file-toolbar">
              <div>
                <h3>当前生产稿</h3>
                <span class="muted"
                  >{{ label(order.file_state) }} · 第
                  {{ order.production_number }} 次提交</span
                >
              </div>
              <a-space wrap v-if="order.can_download"
                ><a-button
                  v-if="order.cover_page_count"
                  :loading="fileBusy"
                  @click="preview('cover')"
                  >预览外壳</a-button
                ><a-button :loading="fileBusy" @click="preview('interior')"
                  >预览内页</a-button
                ><a-button
                  type="primary"
                  :loading="fileBusy"
                  @click="downloadFile('interior')"
                  >下载内页 PDF</a-button
                ><a-button
                  v-if="order.cover_page_count"
                  @click="downloadFile('cover')"
                  >下载外壳 PDF</a-button
                ><a-button @click="downloadInstructions"
                  >下载生产说明</a-button
                ></a-space
              >
            </div>
            <p class="muted">
              文件已由客户端检查并上传，请预览并人工审核。预览和下载直接连接文件存储。
            </p>
            <div class="gap">
              <a-tag
                v-for="check in order.checks.filter(
                  (x) => !x.includes('等待人工'),
                )"
                :key="check"
                >{{ check }}</a-tag
              >
            </div>
            <div v-if="previewURL" class="preview">
              <div class="preview-heading">
                <strong>{{
                  previewRole === "cover" ? "外壳" : "内页（阅读顺序）"
                }}</strong
                ><a-button
                  size="small"
                  :loading="fileBusy"
                  @click="preview(previewRole, true)"
                  >重新加载</a-button
                >
              </div>
              <iframe :src="previewURL" title="生产稿 PDF 预览" />
              <p class="muted">
                未显示 PDF 时，可<a
                  :href="previewURL"
                  target="_blank"
                  rel="noopener noreferrer"
                  >在独立窗口预览</a
                >。授权链接到期会自动更新。
              </p>
            </div>
          </a-tab-pane>
          <a-tab-pane key="delivery" tab="收货与物流"
            ><div class="address">
              <strong
                >{{ order.address.name }} · {{ order.address.phone }}</strong
              >
              <p>{{ order.address.region }} {{ order.address.detail }}</p>
              <a-button size="small" @click="copyAddress"
                >复制收货信息</a-button
              >
            </div>
            <a-empty
              v-if="!order.shipments.length"
              description="尚未登记发货"
            />
            <div v-for="s in order.shipments" :key="s.id" class="shipment">
              <a-tag>{{ s.kind === "reship" ? "补寄" : "首次发货" }}</a-tag
              ><strong>{{ s.carrier }}</strong
              ><a-typography-text copyable>{{
                s.tracking_number
              }}</a-typography-text
              ><span class="muted">{{ date(s.created_at) }}</span
              ><a-button
                v-if="order.allowed_actions.includes('correct_shipment')"
                size="small"
                @click="prepareAction('correct_shipment', s)"
                >更正</a-button
              >
            </div>
            <a-space class="gap"
              ><a-button
                v-for="a in deliveryActions"
                :key="a"
                @click="prepareAction(a)"
                >{{ actions[a] }}</a-button
              ></a-space
            >
            <a-descriptions bordered :column="1"
              ><a-descriptions-item label="订单金额"
                >{{
                  order.total_fen === 0 ? "免费" : "¥" + money(order.total_fen)
                }}
                · {{ label(order.payment_state) }}</a-descriptions-item
              ><a-descriptions-item label="购买与售后约定">{{
                order.spec.terms
              }}</a-descriptions-item></a-descriptions
            >
          </a-tab-pane>
          <a-tab-pane key="payments" tab="支付与退款"
            ><a-empty
              v-if="!order.payments?.length"
              :description="
                order.total_fen === 0 ? '免费订单，无需支付' : '尚未发起支付'
              "
            /><a-card
              v-for="payment in order.payments || []"
              :key="payment.id"
              style="margin-bottom: 12px"
              ><p>
                {{ payment.channel === "alipay" ? "支付宝" : "微信支付" }} · ¥{{
                  money(payment.amount)
                }}
                ·
                {{
                  payment.state === "succeeded"
                    ? "支付成功"
                    : payment.state === "closed"
                      ? "已关闭"
                      : "付款待确认"
                }}
              </p>
              <p>支付单：{{ payment.id }}</p>
              <p>渠道流水：{{ payment.provider_id || "—" }}</p>
              <p>
                支付时间：{{ payment.paid_at ? date(payment.paid_at) : "—" }}
              </p>
              <a-alert
                v-if="payment.last_error"
                :message="payment.last_error"
                type="warning" /></a-card
            ><a-card
              v-for="refund in order.refunds || []"
              :key="refund.id"
              title="原路退款"
              ><p>退款单：{{ refund.id }}</p>
              <p>
                ¥{{ money(refund.amount) }} ·
                {{ refund.state === "success" ? "已退款" : "处理中 / 待确认" }}
                · {{ refund.reason }}
              </p>
              <a-alert
                v-if="refund.last_error"
                :message="refund.last_error"
                type="warning" /></a-card
            ><router-link to="/print-payments"
              >进入支付管理处理交易</router-link
            ></a-tab-pane
          >
          <a-tab-pane key="history" tab="操作记录"
            ><a-timeline
              ><a-timeline-item
                v-for="e in [...order.events].reverse()"
                :key="e.id"
                ><strong>{{ e.message || e.action }}</strong>
                <p v-if="e.details.checklist" class="muted">
                  已检查：{{ e.details.checklist.join("；") }}
                </p>
                <div class="muted">
                  {{ e.actor }} · {{ date(e.created_at) }}
                </div></a-timeline-item
              ></a-timeline
            ></a-tab-pane
          >
        </a-tabs>
      </template></a-spin
    >
    <template #footer
      ><div v-if="order" class="heading footer">
        <span class="muted">{{ elapsed(order.stage_started_at) }}</span
        ><a-space wrap
          ><a-dropdown v-if="secondaryActions.length"
            ><a-button :disabled="actionBusy">更多操作</a-button
            ><template #overlay
              ><a-menu
                ><a-menu-item
                  v-for="a in secondaryActions"
                  :key="a"
                  :danger="['cancel', 'refund'].includes(a)"
                  @click="prepareAction(a)"
                  >{{ actions[a] }}</a-menu-item
                ></a-menu
              ></template
            ></a-dropdown
          ><a-button
            v-if="primaryAction"
            type="primary"
            :disabled="actionBusy"
            @click="prepareAction(primaryAction)"
            >{{ actions[primaryAction] }}</a-button
          ></a-space
        >
      </div></template
    >
  </a-drawer>
</template>
<style scoped src="./PrintOrders.css"></style>
