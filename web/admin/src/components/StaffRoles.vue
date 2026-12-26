<template>
  <a-card title="分配员工角色" style="margin-bottom: 16px">
    <a-space wrap>
      <a-input-search
        v-model:value="id"
        placeholder="员工用户 ID"
        enter-button="查询员工"
        @search="lookup"
        :disabled="busy"
      />
      <template v-if="staff">
        <strong>{{ staff.username }}（{{ staff.user_id }}）</strong>
        <a-select
          v-model:value="codes"
          mode="multiple"
          placeholder="选择角色"
          style="min-width: 260px"
          :disabled="busy"
          :options="
            roles.map((r) => ({
              label: r.name,
              value: r.code,
              disabled: !r.is_active && !staff?.role_codes.includes(r.code),
            }))
          "
        />
        <a-popconfirm
          :title="'确认更新 ' + staff.username + ' 的角色？'"
          @confirm="save"
        >
          <a-button type="primary" :loading="busy">保存员工角色</a-button>
        </a-popconfirm>
      </template>
    </a-space>
  </a-card>
</template>
<script setup lang="ts">
import { ref, watch } from "vue";
import { message } from "ant-design-vue";
import { assignUserRoles, fetchUserRoles } from "../api/modules/users";
import type { RoleItem } from "../api/modules/rbac";
defineProps<{ roles: RoleItem[] }>();
const id = ref(""),
  codes = ref<string[]>([]),
  busy = ref(false);
const staff = ref<Awaited<ReturnType<typeof fetchUserRoles>>>();
watch(id, () => {
  staff.value = undefined;
});
async function lookup() {
  if (busy.value) return;
  staff.value = undefined;
  if (!/^[1-9]\d*$/.test(id.value) || !Number.isSafeInteger(Number(id.value)))
    return message.warning("请输入员工用户 ID");
  busy.value = true;
  try {
    const target = Number(id.value);
    const row = await fetchUserRoles(target);
    if (row.user_id !== target || target !== Number(id.value)) return;
    codes.value = [...row.role_codes];
    staff.value = row;
  } catch {
    message.error("查询失败，请确认用户是员工账号");
  } finally {
    busy.value = false;
  }
}
async function save() {
  if (!staff.value || busy.value) return;
  busy.value = true;
  try {
    const target = staff.value;
    const saved = await assignUserRoles(
      target.user_id,
      [...codes.value],
      target.role_codes,
    );
    if (saved.user_id !== target.user_id || staff.value !== target)
      throw new Error("员工已切换");
    target.role_codes = [...saved.role_codes];
    codes.value = [...saved.role_codes];
    message.success("员工角色已更新");
  } catch {
    staff.value = undefined;
    message.error("保存失败，请重新查询后重试");
  } finally {
    busy.value = false;
  }
}
</script>
