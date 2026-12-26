<script setup lang="ts">
import type { usePrintOrders } from "./usePrintOrders";
const props = defineProps<{ workspace: ReturnType<typeof usePrintOrders> }>();
const {
  actions,
  money,
  order,
  actionError,
  actionBusy,
  actionOpen,
  currentAction,
  actionMessage,
  checked,
  carrier,
  tracking,
  addressConfirmed,
  actionChecks,
  isShipping,
  needsNote,
  trackingValid,
  actionValid,
  submitAction,
} = props.workspace;
</script>
<template>
  <a-modal
    v-model:open="actionOpen"
    :title="actions[currentAction]"
    :confirm-loading="actionBusy"
    :mask-closable="!actionBusy"
    :closable="!actionBusy"
    :cancel-button-props="{ disabled: actionBusy }"
    :ok-button-props="{
      danger: ['cancel', 'refund'].includes(currentAction),
      disabled: !actionValid,
    }"
    ok-text="确认提交"
    cancel-text="返回"
    @ok="submitAction"
  >
    <template v-if="order"
      ><div class="confirm-order">
        <strong>{{ order.title }}</strong>
        <div class="muted">{{ order.number }}</div>
        <p>
          {{ order.spec.title }} · {{ order.quantity }} 份 ·
          {{ order.page_count }} 面内页
        </p>
      </div>
      <a-alert
        v-if="actionError"
        type="error"
        show-icon
        :message="actionError"
        class="gap"
      />
      <p v-if="currentAction === 'needs_revision'">
        用户可在原作品的“装订成册”页面重新提交，保留订单与付款信息。重提须保持规格、份数及内页面数。
      </p>
      <p v-if="currentAction === 'refund'">
        全额退款 ¥{{
          money(order.total_fen)
        }}。未交寄订单将取消；请确认已停止线下制作。
      </p>
      <p v-if="currentAction === 'cancel'">
        {{
          order.payment_state === "paid"
            ? "取消后申请原路退款，到账以微信结果为准。"
            : "此订单取消后不再制作。"
        }}
      </p>
      <p v-if="currentAction === 'refresh_refund'">
        查询原退款单的最新结果；异常仍需按微信返回结果处理，不会重复创建退款。
      </p>
      <a-checkbox-group
        v-if="Object.keys(actionChecks).length"
        v-model:value="checked"
        class="checklist"
        ><a-checkbox
          v-for="(name, key) in actionChecks"
          :key="key"
          :value="key"
          >{{ name }}</a-checkbox
        ></a-checkbox-group
      >
      <a-form layout="vertical"
        ><template v-if="isShipping"
          ><div class="address">
            <strong
              >{{ order.address.name }} · {{ order.address.phone }}</strong
            >
            <p>{{ order.address.region }} {{ order.address.detail }}</p>
          </div>
          <a-form-item label="快递公司" required
            ><a-input v-model:value="carrier" :maxlength="80" /></a-form-item
          ><a-form-item
            label="快递单号"
            required
            :validate-status="tracking && !trackingValid ? 'error' : undefined"
            :help="
              tracking && !trackingValid
                ? '请输入 5–80 位字母、数字或连字符'
                : undefined
            "
            ><a-input v-model:value="tracking" :maxlength="80" /></a-form-item
          ><a-checkbox v-model:checked="addressConfirmed"
            >已核对收货信息与实际交寄单据</a-checkbox
          ></template
        >
        <a-form-item
          v-if="needsNote"
          :label="
            currentAction === 'resolve_after_sale'
              ? '处理结果（用户可见）'
              : '具体原因或核实说明（用户可见）'
          "
          required
          ><a-textarea
            v-model:value="actionMessage"
            :maxlength="1000"
            show-count
            :rows="4"
            :placeholder="
              currentAction === 'needs_revision'
                ? '请注明需要修改的页码、问题和修改要求'
                : '请填写具体说明'
            "
        /></a-form-item>
      </a-form>
    </template>
  </a-modal>
</template>
<style scoped src="./PrintOrders.css"></style>
