<script setup lang="ts">
import type { useMaterialCatalog } from "./useMaterialCatalog";
const props = defineProps<{
  workspace: ReturnType<typeof useMaterialCatalog>;
}>();
const {
  materials,
  versions,
  materialPage,
  materialTotal,
  materialsLoading,
  permissions,
  usageOpen,
  usageRows,
  usageNote,
  saving,
  error,
  materialQuery,
  draft,
  images,
  itemIndex,
  picking,
  preview,
  showHistory,
  editingMaterial,
  editingCategory,
  replacementUpload,
  uploadEnabled,
  categoryOptions,
  loadMaterials,
  addItem,
  restore,
  saveMaterial,
  replaceMaterialFile,
} = props.workspace;
</script>
<template>
  <a-modal v-model:open="picking" title="选择已有素材" :footer="null"
    ><a-input-search
      v-model:value="materialQuery"
      @search="loadMaterials(1)"
    /><a-list
      :data-source="materials.filter((m) => m.active)"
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
            ><a-image :src="item.thumbnail_url" :width="50" />{{ item.name
            }}<a-button
              :disabled="
                draft?.items.some(
                  (i: any) => itemIndex[i.revision]?.id === item.id,
                )
              "
              @click="addItem(item)"
              >加入</a-button
            ></a-space
          ></a-list-item
        ></template
      ></a-list
    ></a-modal
  >
  <a-modal v-model:open="usageOpen" title="素材引用范围" :footer="null"
    ><a-alert v-if="error" :message="error" type="error" />
    <p>{{ usageNote }}</p>
    <a-list :data-source="usageRows"
      ><template #renderItem="{ item }"
        ><a-list-item
          >{{ item.title }} v{{ item.version }} · 素材版本 {{ item.revision
          }}<small
            >{{ item.current ? "当前发布包" : "历史模板固定引用" }} ·
            {{ item.active ? "包已启用" : "包已下架"
            }}<template v-if="item.template">
              · {{ item.template }} 模板 v{{
                item.template_versions.join("、")
              }}</template
            ></small
          ></a-list-item
        ></template
      ></a-list
    ><a-empty
      v-if="!usageRows.length"
      description="暂无当前发布包或固定模板引用"
  /></a-modal>
  <a-modal v-model:open="preview" title="手机预览" :footer="null"
    ><div class="phone" v-if="draft">
      <h2>{{ draft.title }}</h2>
      <p>{{ draft.description }}</p>
      <img v-for="id in draft.previews" :key="id" :src="images[id]?.url" />
      <div class="grid">
        <img
          v-for="item in draft.items"
          :key="item.revision"
          :src="itemIndex[item.revision]?.thumbnail_url"
        />
      </div></div
  ></a-modal>
  <a-modal v-model:open="showHistory" title="历史版本" :footer="null"
    ><a-list :data-source="versions"
      ><template #renderItem="{ item }"
        ><a-list-item
          >v{{ item.version }} · {{ item.created_at
          }}<a-button v-if="permissions.can_edit" @click="restore(item.version)"
            >恢复为新草稿</a-button
          ></a-list-item
        ></template
      ></a-list
    ></a-modal
  >
  <a-modal
    :open="!!editingMaterial"
    title="素材信息（创建新版本）"
    @cancel="editingMaterial = null"
    @ok="saveMaterial"
    ><template v-if="editingMaterial"
      ><a-alert v-if="error" :message="error" type="error" />
      <p>保存将创建新素材版本。引用本素材的包需在草稿中更新版本并重新发布。</p>
      <a-input v-model:value="editingMaterial.name" :maxlength="60" /><label
        >替换图片（直传 OSS，发布新包版本后生效）<input
          type="file"
          :disabled="uploadEnabled !== true || !permissions.can_edit || saving"
          :accept="
            editingMaterial.kind === 'background'
              ? 'image/png,image/webp,image/jpeg'
              : 'image/png,image/webp'
          "
          @change="replaceMaterialFile" /></label
      ><span v-if="replacementUpload"
        >{{ replacementUpload.state }} · {{ replacementUpload.progress }}%
        {{ replacementUpload.error }}</span
      ><a-select
        v-model:value="editingCategory"
        style="width: 100%"
        :options="categoryOptions" /><a-select
        v-model:value="editingMaterial.keywords"
        mode="tags"
        style="width: 100%"
        placeholder="关键词" /><a-select
        v-model:value="editingMaterial.aliases"
        mode="tags"
        style="width: 100%"
        placeholder="别名" /></template
  ></a-modal>
</template>
<style scoped src="./MaterialCatalog.css"></style>
