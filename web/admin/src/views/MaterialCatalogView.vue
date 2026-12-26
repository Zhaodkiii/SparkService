<template>
  <section class="materials">
    <div class="page-heading">
      <div>
        <h1>素材管理</h1>
        <p>维护素材包、更新素材版本，并确认客户端展示范围。</p>
      </div>
    </div>
    <a-alert
      v-if="uploadEnabled === false"
      :message="uploadUnavailableReason || 'OSS 上传暂不可用，请检查 OSS 配置'"
      type="warning"
      show-icon
    />
    <a-alert
      v-if="notice"
      :message="notice"
      type="success"
      closable
      @close="notice = ''"
    />
    <a-alert
      v-if="error"
      :message="error"
      type="error"
      closable
      @close="error = ''"
    />
    <p v-if="syncOptions.can_sync">
      环境：{{ syncOptions.environment }} · 目标：生产环境
      <small v-if="!syncOptions.enabled">{{ syncOptions.reason }}</small>
    </p>
    <MaterialProductionSync
      ref="productionSync"
      @options="(value) => (syncOptions = value)"
      @synced="load()"
    />
    <a-tabs v-model:activeKey="tab">
      <a-tab-pane key="packs" tab="贴纸包与背景库">
        <a-space wrap
          ><a-input-search
            v-model:value="query"
            placeholder="搜索名称"
            @search="load(1)" /><a-button @click="load()">刷新</a-button
          ><a-button
            type="primary"
            v-if="permissions.can_edit"
            @click="openCreate"
            >新建素材包</a-button
          ><a-select
            v-if="!fixedType"
            v-model:value="filterType"
            style="width: 120px"
            :options="[
              { value: '', label: '全部类型' },
              { value: 'sticker', label: '贴纸' },
              { value: 'background', label: '背景' },
            ]" /><a-select
            v-model:value="filterOrigin"
            style="width: 130px"
            :options="[
              { value: '', label: '全部来源' },
              { value: 'independent', label: '独立主题' },
              { value: 'template', label: '模板关联' },
            ]" /><a-select
            v-model:value="filterState"
            style="width: 130px"
            :options="[
              { value: '', label: '全部状态' },
              { value: 'published', label: '已上架' },
              { value: 'draft', label: '未发布' },
              { value: 'withdrawn', label: '已下架' },
            ]"
        /></a-space>
        <a-table
          :data-source="filteredLibraries"
          :columns="columns"
          row-key="id"
          :loading="loading"
          :scroll="{ x: 1100 }"
          :pagination="{
            current: libraryPage,
            pageSize: 20,
            total: libraryTotal,
            showSizeChanger: false,
            showTotal: (total: number) => `共 ${total} 个素材包`,
          }"
          @change="(p: any) => load(p.current)"
        >
          <template #bodyCell="{ column, record }">
            <div v-if="column.key === 'summary'" class="pack-summary">
              <a-image
                v-if="record.cover"
                :src="record.cover.url"
                :width="64"
              /><span v-else class="missing-cover">待补封面</span>
              <div>
                <strong>{{ record.title }}</strong
                ><small
                  >{{
                    ["sticker", "background"].includes(record.type)
                      ? "贴纸包"
                      : "背景库"
                  }}
                  · {{ record.template_title || "独立主题" }}</small
                >
              </div>
            </div>
            <span v-else-if="column.key === 'count'"
              >{{ record.count }} /
              {{ record.total_count ?? record.count }}</span
            >
            <span v-else-if="column.key === 'display'"
              >{{ record.gallery_visible ? "贴纸馆可见" : "贴纸馆未展示"
              }}<small v-if="record.display_reason">{{
                record.display_reason
              }}</small
              ><small v-if="record.template_id"
                >配套管理：更多 → 关联整本手帐</small
              ></span
            >
            <span v-else-if="column.key === 'production_sync'"
              >{{ record.production_sync?.label || "—"
              }}<small v-if="record.production_sync?.target_version"
                >生产 v{{ record.production_sync.target_version }}</small
              ><small v-if="record.production_sync?.checked_at"
                >核实：{{
                  dayjs(record.production_sync.checked_at).format("MM-DD HH:mm")
                }}</small
              ></span
            >
            <span v-else-if="column.key === 'updated'"
              >{{
                record.updated_at
                  ? dayjs(record.updated_at).format("MM-DD HH:mm")
                  : "—"
              }}<small>{{ record.updated_by || "" }}</small></span
            >

            <span v-else-if="column.key === 'sort'"
              >{{ record.featured ? "推荐 · " : ""
              }}{{ record.sort_order }}</span
            >
            <span v-else-if="column.key === 'state'"
              >{{
                record.version === 0
                  ? "未发布"
                  : record.active
                    ? "已发布"
                    : "已下架"
              }}
              · v{{ record.version
              }}<small v-if="record.has_draft_changes" class="draft-badge"
                >有未发布修改</small
              ></span
            >
            <a-space v-else-if="column.key === 'actions'">
              <a-button @click="edit(record)">{{
                permissions.can_edit ? "编辑" : "查看"
              }}</a-button>
              <a-dropdown :trigger="['click']"
                ><a-button>更多</a-button
                ><template #overlay
                  ><a-menu :selectable="false">
                    <a-menu-item
                      v-if="syncOptions.can_sync"
                      :disabled="
                        !syncOptions.enabled ||
                        !record.version ||
                        !record.active ||
                        !!record.template_id ||
                        !['sticker', 'background'].includes(record.type)
                      "
                      @click="productionSync?.open(record)"
                      >同步到生产</a-menu-item
                    >
                    <a-menu-item @click="lifecycle?.openLinks(record)"
                      >关联整本手帐</a-menu-item
                    >
                    <a-menu-item
                      v-if="permissions.can_delete"
                      danger
                      @click="lifecycle?.previewDelete(record)"
                      >删除整套</a-menu-item
                    >
                    <a-menu-item
                      v-if="pricingAuth.hasPermission('billing.view_pricing')"
                      ><router-link
                        :to="{
                          path: '/billing',
                          query: {
                            target_kind: 'sticker_library',
                            target_id: record.id,
                          },
                        }"
                        >配置收费策略</router-link
                      ></a-menu-item
                    >
                    <a-menu-item @click="history(record)">历史版本</a-menu-item>
                    <a-menu-item
                      v-if="permissions.can_edit"
                      @click="
                        error = '';
                        placementEdit = { ...record };
                      "
                      >展示设置</a-menu-item
                    >
                    <a-menu-item
                      v-if="permissions.can_takedown"
                      :disabled="!record.version"
                      :danger="record.active"
                      @click="confirmLibraryAvailability(record)"
                      >{{
                        record.active ? "下架素材包" : "上架素材包"
                      }}</a-menu-item
                    >
                  </a-menu></template
                ></a-dropdown
              >
            </a-space>
          </template>
        </a-table>
      </a-tab-pane>
      <a-tab-pane key="items" tab="单张素材">
        <a-input-search
          v-model:value="materialQuery"
          placeholder="搜索素材"
          @search="loadMaterials(1)"
        />
        <a-list
          :data-source="materials"
          :loading="materialsLoading"
          :pagination="{
            current: materialPage,
            pageSize: 20,
            total: materialTotal,
            showSizeChanger: false,
            onChange: (page: number) => loadMaterials(page),
          }"
          ><template #renderItem="{ item }"
            ><a-list-item
              ><a-space
                ><a-image :src="item.thumbnail_url" :width="64" /><span
                  >{{ item.name }} · {{ item.kind }} /
                  {{ item.subcategory }}</span
                ><a-button
                  v-if="permissions.can_edit"
                  @click="editMaterial(item)"
                  >修改信息</a-button
                ><a-button @click="showUsage(item)">查看引用</a-button
                ><a-button
                  v-if="permissions.can_takedown"
                  danger
                  @click="confirmMaterialAvailability(item)"
                  >{{ item.active ? "全局下架" : "恢复上架" }}</a-button
                ></a-space
              ></a-list-item
            ></template
          ></a-list
        >
      </a-tab-pane>
      <a-tab-pane key="dictionary" tab="分类与标签">
        <a-space wrap
          ><a-select
            v-model:value="dictionaryTarget"
            :options="[
              { value: 'categories', label: '分类' },
              { value: 'tags', label: '标签' },
            ]"
            @change="loadDictionary"
          /><a-button @click="loadDictionary">刷新</a-button
          ><a-button
            v-if="permissions.can_edit"
            @click="
              dictionaryEdit = {
                title: '',
                active: true,
                kind: 'illustration',
                subcategory: '',
              }
            "
            >新增</a-button
          ></a-space
        >
        <a-list :data-source="dictionaryRows"
          ><template #renderItem="{ item }"
            ><a-list-item
              >{{ item.title }} · {{ item.kind }} {{ item.subcategory }} ·
              {{ item.active ? "启用" : "停用"
              }}<a-button
                v-if="permissions.can_edit"
                @click="dictionaryEdit = { ...item }"
                >编辑</a-button
              ></a-list-item
            ></template
          ></a-list
        >
      </a-tab-pane>
      <a-tab-pane key="audit" tab="发布与操作记录"
        ><a-button @click="loadAudit">刷新</a-button
        ><a-table
          :data-source="logs"
          :columns="[
            { title: '操作', dataIndex: 'action' },
            { title: '时间', dataIndex: 'created_at' },
            { title: '操作者', dataIndex: 'actor_id' },
            { title: '详情', key: 'detail' },
          ]"
          row-key="id"
          ><template #bodyCell="{ column, record }"
            ><code v-if="column.key === 'detail'">{{
              JSON.stringify(record.detail)
            }}</code></template
          ></a-table
        ></a-tab-pane
      >
      <a-tab-pane key="lifecycle" tab="回收站与 OSS 清理" force-render
        ><MaterialLifecyclePanel
          ref="lifecycle"
          :type="fixedType"
          :can-delete="permissions.can_delete"
          :can-link="permissions.can_link"
          @changed="load()"
      /></a-tab-pane>
    </a-tabs>
    <a-modal
      :open="!!placementEdit"
      title="展示设置"
      @cancel="placementEdit = null"
      @ok="savePlacement"
      ><a-alert
        v-if="placementEdit && error"
        :message="error"
        type="error" /><a-form v-if="placementEdit" layout="vertical"
        ><a-form-item label="推荐"
          ><a-switch v-model:checked="placementEdit.featured" /></a-form-item
        ><a-form-item label="推荐顺序（数字越小越靠前，推荐包优先）"
          ><a-input-number
            v-model:value="placementEdit.sort_order"
            :min="0" /></a-form-item
        ><a-form-item label="上新标记截止时间（本地时区）"
          ><a-date-picker
            :value="
              placementEdit.new_until ? dayjs(placementEdit.new_until) : null
            "
            show-time
            @change="
              (v: any) => (placementEdit.new_until = v ? v.toISOString() : null)
            " /></a-form-item></a-form
    ></a-modal>
    <a-modal
      :open="!!dictionaryEdit"
      title="维护分类或标签"
      @cancel="dictionaryEdit = null"
      @ok="saveDictionary"
      ><template v-if="dictionaryEdit"
        ><a-alert v-if="error" :message="error" type="error" /><a-input
          v-model:value="dictionaryEdit.title"
          placeholder="中文名称" /><template
          v-if="dictionaryTarget === 'categories'"
          ><a-select
            v-model:value="dictionaryEdit.kind"
            :options="
              categories.map((c) => ({ value: c.kind, label: c.title }))
            " /><a-input
            v-model:value="dictionaryEdit.subcategory"
            placeholder="英文稳定标识，如 botanical"
            :disabled="!!dictionaryEdit.id" /></template
        ><a-switch
          v-model:checked="dictionaryEdit.active"
          checked-children="启用"
          un-checked-children="停用" /></template
    ></a-modal>
    <a-modal
      v-model:open="creating"
      title="新建素材包"
      :confirm-loading="creatingBusy"
      @ok="create"
    >
      <a-alert v-if="error" :message="error" type="error" />
      <a-form layout="vertical"
        ><a-form-item label="素材包名称" required
          ><a-input
            v-model:value="newTitle"
            placeholder="例如：秋日旅行"
            :maxlength="60"
        /></a-form-item>
        <a-form-item label="类型"
          ><a-select
            v-if="!fixedType"
            v-model:value="newType"
            :options="[
              { value: 'sticker', label: '贴纸' },
              { value: 'background', label: '背景' },
            ]"
            @change="
              newTemplate = '';
              searchTemplates('');
            "
        /></a-form-item>
        <a-form-item label="关联整本手帐（可选，下一次发布手帐时生效）"
          ><a-select
            v-model:value="newTemplate"
            allow-clear
            show-search
            :filter-option="false"
            :loading="templatesLoading"
            :options="templateOptions"
            placeholder="按模板名称搜索"
            @search="searchTemplates" /></a-form-item
      ></a-form>
    </a-modal>
    <MaterialDraft :workspace="workspace" />
    <MaterialDialogs :workspace="workspace" />
  </section>
</template>
<script setup lang="ts">
import MaterialProductionSync from "./MaterialProductionSync.vue";
import MaterialLifecyclePanel from "./MaterialLifecyclePanel.vue";
import { useMaterialCatalog } from "../features/materials/useMaterialCatalog";
import MaterialDraft from "../features/materials/MaterialDraft.vue";
import MaterialDialogs from "../features/materials/MaterialDialogs.vue";
const workspace = useMaterialCatalog();
const {
  pricingAuth,
  fixedType,
  lifecycle,
  productionSync,
  syncOptions,
  dayjs,
  materials,
  logs,
  categories,
  filterType,
  filterOrigin,
  filterState,
  filteredLibraries,
  libraryPage,
  libraryTotal,
  materialPage,
  materialTotal,
  materialsLoading,
  permissions,
  creatingBusy,
  templatesLoading,
  templateOptions,
  loading,
  error,
  query,
  materialQuery,
  tab,
  creating,
  newTitle,
  newType,
  newTemplate,
  dictionaryTarget,
  dictionaryRows,
  dictionaryEdit,
  columns,
  placementEdit,
  savePlacement,
  uploadUnavailableReason,
  notice,
  uploadEnabled,
  load,
  openCreate,
  searchTemplates,
  create,
  edit,
  confirmLibraryAvailability,
  loadMaterials,
  showUsage,
  confirmMaterialAvailability,
  history,
  loadAudit,
  editMaterial,
  loadDictionary,
  saveDictionary,
} = workspace;
</script>
<style scoped src="../features/materials/MaterialCatalog.css"></style>
