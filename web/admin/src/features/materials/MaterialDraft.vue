<script setup lang="ts">
import type { useMaterialCatalog } from "./useMaterialCatalog";
const props = defineProps<{
  workspace: ReturnType<typeof useMaterialCatalog>;
}>();
const {
  dayjs,
  permissions,
  saving,
  error,
  selected,
  draft,
  baseVersion,
  dirty,
  images,
  itemIndex,
  preview,
  dragIndex,
  uploads,
  uploadStateLabel,
  discardUpload,
  selectedItems,
  batchCategory,
  draftSavedAt,
  uploadUnavailableReason,
  notice,
  uploadEnabled,
  bindings,
  latestFor,
  outdatedCount,
  updateItem,
  updateAllItems,
  publishIssues,
  categoryOptions,
  closeEditor,
  save,
  reviewPublish,
  showPicker,
  move,
  drop,
  uploadFiles,
  runUpload,
  toggleItem,
  selectAllItems,
  applyBatchCategory,
  reloadDraft,
} = props.workspace;
</script>
<template>
  <a-drawer
    :open="!!selected"
    width="min(1100px, 96vw)"
    title="素材包草稿"
    @close="closeEditor"
  >
    <template v-if="draft && selected">
      <a-alert v-if="error" :message="error" type="error" show-icon />
      <a-alert v-if="notice" :message="notice" type="success" show-icon />
      <a-alert
        v-if="uploadEnabled === false"
        :message="
          uploadUnavailableReason || 'OSS 上传暂不可用，当前可选用已有素材'
        "
        type="warning"
      />
      <p>
        当前发布版本：v{{
          baseVersion
        }}。保存草稿不会改变客户端内容；发布新版本后，已下架的包仍保持下架。
      </p>
      <a-collapse v-if="bindings.length"
        ><a-collapse-panel key="bindings" header="模板固定版本关联"
          ><p
            v-for="binding in bindings"
            :key="
              binding.preset_version__template_id +
              ':' +
              binding.preset_version__number
            "
          >
            {{
              binding.preset_version__template__title ||
              selected.template_title ||
              "关联模板"
            }}
            v{{ binding.preset_version__number }} → 素材包 v{{
              binding.library_version__number
            }}
          </p>
          <p>
            发布素材包不会替换历史模板绑定，请在发布新模板版本时确认配套内容。
          </p></a-collapse-panel
        ></a-collapse
      >
      <a-alert
        v-if="dirty"
        message="有未保存修改，请保存后发布或离开。"
        type="warning"
      />
      <a-form layout="vertical" :disabled="!permissions.can_edit || saving">
        <a-form-item label="名称"
          ><a-input
            v-model:value="draft.title"
            :maxlength="60"
            @change="dirty = true"
        /></a-form-item>
        <a-form-item label="介绍"
          ><a-textarea
            v-model:value="draft.description"
            :maxlength="1000"
            @change="dirty = true"
        /></a-form-item>
        <a-form-item label="标签"
          ><a-select
            v-model:value="draft.tags"
            mode="tags"
            @change="dirty = true"
        /></a-form-item>
        <p class="upload-help">
          封面：至少 512×512 方图；展示图：宽度至少 750px，最多 8 张；贴纸：透明
          PNG/WebP，单张最多 10MB。浏览器本地检查并生成缩略图，两张图片均直传
          OSS。
        </p>
        <a-space wrap
          ><label
            >封面
            <input
              type="file"
              :disabled="
                uploadEnabled !== true || !permissions.can_edit || saving
              "
              accept="image/png,image/webp,image/jpeg"
              @change="(e) => uploadFiles(e, 'cover')" /></label
          ><label
            >展示图
            <input
              type="file"
              :disabled="
                uploadEnabled !== true || !permissions.can_edit || saving
              "
              multiple
              accept="image/png,image/webp,image/jpeg"
              @change="(e) => uploadFiles(e, 'preview')" /></label
          ><label
            >单张素材
            <input
              type="file"
              :disabled="
                uploadEnabled !== true || !permissions.can_edit || saving
              "
              multiple
              :accept="
                selected.type === 'background'
                  ? 'image/png,image/webp,image/jpeg'
                  : 'image/png,image/webp'
              "
              @change="(e) => uploadFiles(e, selected.type)" /></label
        ></a-space>
        <a-space wrap
          ><a-image
            v-if="images[draft.cover]"
            :src="images[draft.cover].url"
            :width="100"
          />
          <div v-for="(id, index) in draft.previews" :key="id">
            <a-image
              v-if="images[id]"
              :src="images[id].url"
              :width="100"
            /><a-button
              size="small"
              @click="
                draft.previews.splice(index, 1);
                dirty = true;
              "
              >移除展示图</a-button
            >
          </div></a-space
        >
        <a-list :data-source="uploads"
          ><template #renderItem="{ item }"
            ><a-list-item
              >{{ item.name }} · {{ uploadStateLabel(item.state) }}
              {{ item.progress || 0 }}% {{ item.error
              }}<a-button
                v-if="item.state === 'failed'"
                :disabled="item.running"
                @click="runUpload(item)"
                >重试</a-button
              ><a-button
                v-if="item.state === 'failed'"
                @click="discardUpload(item)"
                >放弃此文件</a-button
              ></a-list-item
            ></template
          ></a-list
        >
        <a-button
          :disabled="!permissions.can_edit || saving"
          @click="showPicker"
          >从全局素材加入</a-button
        ><a-button
          :disabled="!outdatedCount || !permissions.can_edit || saving"
          @click="updateAllItems"
          >更新 {{ outdatedCount }} 张素材至最新版本</a-button
        >
        <a-space wrap
          ><a-button @click="selectAllItems">全选 / 取消全选</a-button
          ><a-select
            v-model:value="batchCategory"
            :options="categoryOptions"
            placeholder="批量分类"
            style="width: 220px"
          /><a-button
            :disabled="!selectedItems.length || !batchCategory"
            @click="applyBatchCategory"
            >应用至所选</a-button
          ></a-space
        >
        <a-list :data-source="draft.items" bordered
          ><template #renderItem="{ item, index }"
            ><a-list-item
              :draggable="permissions.can_edit && !saving"
              @dragstart="dragIndex = index"
              @dragover.prevent
              @drop="drop(index)"
              ><a-space
                ><a-checkbox
                  :checked="selectedItems.includes(item.revision)"
                  @change="toggleItem(item.revision)"
                /><a-image
                  v-if="itemIndex[item.revision]"
                  :src="itemIndex[item.revision].thumbnail_url"
                  :width="60"
                /><span>{{
                  itemIndex[item.revision]?.name || item.revision
                }}</span
                ><a-button
                  v-if="latestFor(item)?.revision > item.revision"
                  @click="updateItem(item)"
                  >更新版本</a-button
                ><a-button @click="move(index, -1)">上移</a-button
                ><a-button @click="move(index, 1)">下移</a-button
                ><a-button
                  danger
                  @click="
                    draft.items.splice(index, 1);
                    dirty = true;
                  "
                  >从本包移除</a-button
                ></a-space
              ></a-list-item
            ></template
          ></a-list
        >
      </a-form>
      <div class="editor-footer">
        <small>{{
          saving
            ? "正在保存或校验…"
            : dirty
              ? "草稿有未保存修改"
              : draftSavedAt
                ? "草稿已保存 · " + dayjs(draftSavedAt).format("HH:mm:ss")
                : "当前草稿已加载"
        }}</small>
        <p v-if="publishIssues.length">
          发布前需处理：{{ publishIssues.join("；") }}
        </p>
        <a-space
          ><a-button v-if="permissions.can_edit" :loading="saving" @click="save"
            >保存草稿</a-button
          ><a-button @click="reloadDraft">重新加载草稿</a-button
          ><a-button @click="preview = true">手机预览</a-button
          ><a-button
            v-if="permissions.can_publish"
            type="primary"
            :disabled="dirty || publishIssues.length > 0"
            :loading="saving"
            @click="reviewPublish"
            >校验并发布</a-button
          ></a-space
        >
      </div>
    </template>
  </a-drawer>
</template>
<style scoped src="./MaterialCatalog.css"></style>
