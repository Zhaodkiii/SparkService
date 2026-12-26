<script setup lang="ts">
import type { useBilling } from "./useBilling";
const props = defineProps<{ workspace: ReturnType<typeof useBilling> }>();
const {
  modes,
  kindLabel,
  policyLabel,
  formatDate,
  rights,
  router,
  canEdit,
  canPublish,
  selected,
  draft,
  savedBody,
  draftHash,
  preview,
  stale,
  busy,
  detailLoading,
  detailError,
  activeTab,
  history,
  dirty,
  unsaved,
  diamond,
  bundleOptions,
  bundleQuery,
  bundlePage,
  bundleTotal,
  bundleBusy,
  bundleName,
  bundleIds,
  rules,
  close,
  loadHistory,
  save,
  inspect,
  publish,
  discard,
  reloadDetail,
  loadBundles,
} = props.workspace;
</script>
<template>
  <a-drawer
    :open="!!selected"
    :title="selected?.title || '内容策略'"
    width="min(760px, 100vw)"
    :mask-closable="!busy"
    :closable="!busy"
    @close="close"
  >
    <a-spin :spinning="detailLoading"
      ><a-alert v-if="detailError" type="error" :message="detailError" show-icon
        ><template #action
          ><a-button :disabled="busy" @click="reloadDetail"
            >重新加载</a-button
          ></template
        ></a-alert
      >
      <template v-if="selected && !detailLoading && draft.access_mode">
        <div class="detail-meta">
          <a-tag>{{ kindLabel(selected.target_kind) }}</a-tag
          ><span
            >线上版本
            {{ selected.revision ? "v" + selected.revision : "尚未发布" }}</span
          ><a-button
            v-if="selected.content_path"
            type="link"
            @click="router.push(selected.content_path)"
            >管理内容 ↗</a-button
          >
        </div>
        <a-tabs
          v-model:active-key="activeTab"
          @change="
            (k: string) => {
              if (k === 'history') loadHistory();
            }
          "
          ><a-tab-pane
            key="edit"
            :tab="canEdit ? '编辑与发布' : '策略详情'" /><a-tab-pane
            key="history"
            tab="版本历史"
        /></a-tabs>
        <template v-if="activeTab === 'history'"
          ><a-empty
            v-if="!history.length"
            description="尚无已发布版本"
          /><a-timeline
            ><a-timeline-item v-for="h in history" :key="h.revision"
              ><strong>v{{ h.revision }} · {{ policyLabel(h) }}</strong
              ><small
                >{{ h.published_by }} · {{ formatDate(h.created_at) }}</small
              >
              <p>{{ h.change_reason || "历史版本未记录变更原因" }}</p>
              <small
                >附赠 {{ h.bundled_grants.length }} 个素材包 · 条款
                {{ h.terms_version }}</small
              ></a-timeline-item
            ></a-timeline
          ></template
        >
        <template v-else>
          <a-alert
            v-if="stale"
            type="warning"
            show-icon
            message="旧草稿已过期，当前表单已加载最新线上策略。请对比后重新填写并保存。"
            :description="`旧草稿：${policyLabel(stale)}；原因：${stale.change_reason}；附赠 ${stale.bundled_grants?.length || 0} 个素材包`"
          />
          <a-button
            v-if="stale && canEdit"
            :disabled="busy"
            style="margin-bottom: 12px"
            @click="
              draft = {
                ...JSON.parse(JSON.stringify(stale)),
                expected_revision: selected.revision,
                change_reason: '',
              }
            "
            >载入旧草稿内容，基于最新版本重新编辑</a-button
          >
          <a-alert
            v-if="!canEdit"
            type="info"
            message="当前为只读模式；草稿由具有编辑权限的操作员修改。"
          />
          <div class="compare">
            <div>
              <small>当前生效</small><strong>{{ policyLabel(selected) }}</strong
              ><small
                >附赠 {{ selected.bundled_grants?.length || 0 }} 个素材包</small
              ><small v-for="g in selected.bundled_grants" :key="g.target_id">{{
                bundleName(g.target_id)
              }}</small
              ><small>条款：{{ selected.terms_version }}</small>
            </div>
            <div>
              <small>{{
                dirty ? "未保存修改" : savedBody ? "已保存草稿" : "待配置草稿"
              }}</small
              ><strong>{{ policyLabel(draft) }}</strong
              ><small
                >附赠 {{ draft.bundled_grants?.length || 0 }} 个素材包</small
              ><small v-for="g in draft.bundled_grants" :key="g.target_id">{{
                bundleName(g.target_id)
              }}</small
              ><small>条款：{{ draft.terms_version }}</small>
            </div>
          </div>
          <a-form
            :ref="props.workspace.policyForm"
            :model="draft"
            :disabled="busy || !canEdit"
            layout="vertical"
          >
            <a-form-item label="使用方式"
              ><a-select v-model:value="draft.access_mode" :options="modes"
            /></a-form-item>
            <a-form-item
              v-if="diamond"
              label="永久解锁价格（钻石）"
              name="diamond_price"
              :rules="rules.diamond_price"
              ><a-input-number
                v-model:value="draft.diamond_price"
                :min="1"
                :max="1000000"
                :precision="0"
                style="width: 100%"
            /></a-form-item>
            <a-form-item
              v-if="selected.target_kind === 'template'"
              label="永久解锁时附赠的贴纸 / 背景包"
              ><a-select
                v-model:value="bundleIds"
                mode="multiple"
                show-search
                :filter-option="false"
                :options="bundleOptions"
                :loading="bundleBusy"
                placeholder="搜索已发布的素材包"
                @focus="loadBundles()"
                @search="(q: string) => loadBundles(q)"
              /><a-button
                v-if="bundlePage * 20 < bundleTotal"
                type="link"
                :loading="bundleBusy"
                @click="loadBundles(bundleQuery, true)"
                >加载更多素材包</a-button
              ><small
                >最多 30
                个；仅随钻石永久解锁授予附赠许可，修改时保留已有配置。</small
              ></a-form-item
            >
            <a-form-item
              label="变更说明"
              name="change_reason"
              :rules="rules.change_reason"
              ><a-textarea
                v-model:value="draft.change_reason"
                :maxlength="500"
                show-count
                :rows="3"
                placeholder="说明调整原因，例如：新增主题包，首次设置永久解锁价格"
            /></a-form-item>
          </a-form>
          <div class="rights">
            <strong>发布后，用户将获得什么</strong>
            <div v-for="r in rights(draft.access_mode)" :key="r.user">
              <span>{{ r.user }}</span
              ><span>{{ r.result }}</span>
            </div>
            <small>使用仍受内容可用状态影响；已拥有用户按原许可交付。</small>
          </div>
          <a-space wrap class="draft-actions"
            ><a-button
              v-if="canEdit"
              type="primary"
              :loading="busy"
              @click="save"
              >保存草稿</a-button
            ><a-button :disabled="unsaved || busy" @click="inspect"
              >校验与查看影响</a-button
            ><a-popconfirm
              v-if="canEdit && draftHash"
              title="放弃已保存草稿及当前输入？线上策略不会变化。"
              @confirm="discard"
              ><a-button danger :disabled="busy"
                >放弃草稿</a-button
              ></a-popconfirm
            ></a-space
          >
          <p v-if="unsaved" class="muted">请先保存草稿，再校验与发布。</p>
          <p v-if="!canPublish" class="muted">
            保存后，请具有“收费策略发布”权限的管理员打开此内容，校验并发布。
          </p>
          <section v-if="preview && !unsaved" class="impact">
            <h3>发布前检查</h3>
            <a-alert
              v-for="b in preview.blockers"
              :key="b.code + b.message"
              type="error"
              show-icon
              :message="b.message"
              ><template #action
                ><a-button
                  v-if="b.destination && b.destination !== '/billing'"
                  type="link"
                  @click="router.push(b.destination)"
                  >检查内容</a-button
                ></template
              ></a-alert
            ><a-alert
              v-if="preview.can_publish"
              type="success"
              message="当前发布条件校验通过；提交时将再次检查版本和配置。"
              show-icon
            />
            <p>
              永久拥有用户：{{ preview.owned_users }} 人 · 待处理订单：{{
                preview.pending_orders
              }}
              笔
            </p>
            <p v-for="w in preview.warnings" :key="w" class="muted">
              {{ w }}
            </p>
            <a-popconfirm
              :title="`确认发布「${selected.title}」的新策略？`"
              :description="`${policyLabel(selected)} → ${policyLabel(draft)}；附赠 ${selected.bundled_grants?.length || 0} → ${draft.bundled_grants?.length || 0} 个素材包。已永久解锁用户保留原许可。`"
              ok-text="确认发布"
              cancel-text="再检查一下"
              @confirm="publish"
              ><a-button
                type="primary"
                :disabled="!canPublish || !preview.can_publish || busy"
                :loading="busy"
                >发布已校验草稿</a-button
              ></a-popconfirm
            >
          </section>
        </template></template
      ></a-spin
    >
  </a-drawer>
</template>
<style scoped src="./Billing.css"></style>
