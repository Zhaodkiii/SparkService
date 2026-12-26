<template>
  <a-alert v-if="loadError" type="error" message="角色或权限目录加载失败">
    <template #action><a-button @click="load">重新加载</a-button></template>
  </a-alert>
  <StaffRoles v-else-if="catalogReady" :roles="roles" />
  <a-row :gutter="16">
    <a-col :span="10">
      <a-card title="角色列表">
        <a-space style="margin-bottom: 12px">
          <a-input v-model:value="roleForm.name" placeholder="角色名" />
          <a-input v-model:value="roleForm.code" placeholder="角色编码" />
          <a-button type="primary" :loading="creating" @click="onCreateRole"
            >新增角色</a-button
          >
        </a-space>
        <a-table
          :data-source="roles"
          row-key="id"
          :pagination="false"
          :row-selection="roleSelection"
        >
          <a-table-column title="名称" data-index="name" />
          <a-table-column title="编码" data-index="code" />
          <a-table-column title="状态">
            <template #default="{ record }">{{
              record.is_active ? "启用" : "禁用"
            }}</template>
          </a-table-column>
        </a-table>
      </a-card>
    </a-col>
    <a-col :span="14">
      <a-card :title="roleTitle" :loading="reading">
        <a-table
          :data-source="permissions"
          row-key="code"
          :pagination="false"
          :row-selection="permSelection"
        >
          <a-table-column title="名称" data-index="name" />
          <a-table-column title="编码" data-index="code" />
          <a-table-column title="类型" data-index="permission_type" />
          <a-table-column title="路径" data-index="path" />
        </a-table>
        <a-button
          type="primary"
          :disabled="!ready"
          :loading="saving"
          style="margin-top: 12px"
          @click="onAssignPermissions"
          >保存角色权限</a-button
        >
      </a-card>
    </a-col>
  </a-row>
</template>

<script setup lang="ts">
import StaffRoles from "../components/StaffRoles.vue";
import { computed, onMounted, reactive, ref } from "vue";
import { message } from "ant-design-vue";
import {
  assignRolePermissions,
  createRole,
  fetchPermissions,
  fetchRolePermissions,
  fetchRoles,
  type PermissionItem,
  type RoleItem,
} from "../api/modules/rbac";

const roles = ref<RoleItem[]>([]);
const permissions = ref<PermissionItem[]>([]);
const selectedRoleId = ref<number | null>(null);
const selectedPermissionCodes = ref<string[]>([]);
const roleForm = reactive({ name: "", code: "", description: "" });

const creating = ref(false);
const loadError = ref(false);
const catalogReady = ref(false);
let catalogSequence = 0;
const reading = ref(false);
const saving = ref(false);
const loadedRoleId = ref<number | null>(null);
let sequence = 0;
let original: string[] = [];
const ready = computed(
  () =>
    !!selectedRoleId.value &&
    loadedRoleId.value === selectedRoleId.value &&
    !loadError.value &&
    !reading.value &&
    !saving.value,
);
const roleTitle = computed(
  () =>
    roles.value.find((r) => r.id === selectedRoleId.value)?.name ??
    "请选择角色",
);
const roleSelection = computed(() => ({
  type: "radio" as const,
  selectedRowKeys: selectedRoleId.value ? [selectedRoleId.value] : [],
  onChange: async (keys: (string | number)[]) => {
    if (saving.value) return;
    const id = Number(keys[0]);
    const current = ++sequence;
    selectedRoleId.value = id;
    loadedRoleId.value = null;
    selectedPermissionCodes.value = [];
    reading.value = true;
    try {
      const data = await fetchRolePermissions(id);
      if (current !== sequence || data.role_id !== id) return;
      original = [...data.permission_codes];
      selectedPermissionCodes.value = data.permission_codes;
      loadedRoleId.value = id;
    } catch {
      if (current === sequence) message.error("读取角色权限失败，请重新选择");
    } finally {
      if (current === sequence) reading.value = false;
    }
  },
}));

const permSelection = computed(() => ({
  selectedRowKeys: selectedPermissionCodes.value,
  getCheckboxProps: (row: PermissionItem) => ({
    disabled: !ready.value || (!row.is_active && !original.includes(row.code)),
  }),
  onChange: (keys: (string | number)[]) => {
    if (!ready.value) return;
    selectedPermissionCodes.value = keys.map((k) => String(k));
  },
}));

async function load() {
  const stamp = ++catalogSequence;
  try {
    const [nextRoles, nextPermissions] = await Promise.all([
      fetchRoles(),
      fetchPermissions(),
    ]);
    if (stamp !== catalogSequence) return;
    roles.value = nextRoles;
    permissions.value = nextPermissions;
    catalogReady.value = true;
    loadError.value = false;
  } catch {
    if (stamp === catalogSequence) loadError.value = true;
  }
}

async function onCreateRole() {
  if (creating.value) return;
  const name = roleForm.name.trim(),
    code = roleForm.code.trim();
  if (!name || !code) {
    message.warning("请输入角色名与编码");
    return;
  }
  creating.value = true;
  try {
    await createRole({ ...roleForm, name, code });
    roleForm.name = "";
    roleForm.code = "";
    roleForm.description = "";
    message.success("角色已创建");
    await load();
  } catch {
    message.error("创建失败，请检查角色名和编码是否重复");
  } finally {
    creating.value = false;
  }
}

async function onAssignPermissions() {
  if (!ready.value || !selectedRoleId.value) {
    message.warning("请先选择角色");
    return;
  }
  saving.value = true;
  try {
    const result = await assignRolePermissions(
      selectedRoleId.value,
      [...selectedPermissionCodes.value],
      original,
    );
    if (result.role_id !== selectedRoleId.value) throw new Error("角色已切换");
    original = [...result.permission_codes];
    selectedPermissionCodes.value = [...original];
    message.success("角色权限已更新");
  } catch {
    loadedRoleId.value = null;
    message.error("未能确认保存结果，请重新选择角色后核对");
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>
