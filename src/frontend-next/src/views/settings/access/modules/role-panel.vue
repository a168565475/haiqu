<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import { withDescendants } from '@/components/access/department-tree';
import { useAccessContext } from '../access-context';
import type { DialogKind } from '../access-text';
import PermissionMatrix from './permission-matrix.vue';
import RoleList from './role-list.vue';

const { data, roleGrants, dialogs, departmentMaintenance, requestDeletion } = useAccessContext();
const { roles, departmentList, saving, stale, canManageAccess, canManageOrganization } = data;
const { departmentId, roleId, role, dirty, changes, roleQuery, roleFilter, visibleRoles } = roleGrants;
const { chooseDepartment, chooseRole, resetDraft } = roleGrants;

const departmentItems = computed(() => {
  const count = (id: string) => {
    const ids = withDescendants(departmentList.value, id);
    return roles.value.filter(item => item.department_id && ids.has(item.department_id)).length;
  };
  return [
    { id: 'all', name: '全部部门', note: roles.value.length },
    ...departmentList.value.map(item => ({
      id: item.id,
      name: item.status === 'INACTIVE' ? `${item.unit_name}（停用）` : item.unit_name,
      note: count(item.id),
      depth: item.depth
    })),
    { id: 'unclassified', name: '未分类', note: roles.value.filter(item => !item.department_id).length }
  ];
});
const roleItems = computed(() =>
  visibleRoles.value.map(item => ({
    id: item.id,
    name: item.display_name,
    note: item.archived ? '已停用' : ''
  }))
);
const roleActions = computed(() => [
  { kind: 'editRole' as DialogKind, label: '修改资料', disabled: !canManageAccess.value },
  { kind: 'roleDepartment' as DialogKind, label: '调整部门', disabled: !canManageOrganization.value },
  {
    kind: 'copyRole' as DialogKind,
    label: '复制为新角色',
    disabled: !canManageAccess.value || Boolean(role.value?.archived)
  },
  {
    kind: 'archiveRole' as DialogKind,
    label: role.value?.archived ? '启用角色' : '停用角色',
    disabled: !canManageAccess.value
  }
]);
</script>

<template>
  <div class="access-department-layout">
    <RoleList
      class="access-role-list access-department-list"
      title="部门"
      :items="departmentItems"
      :current="departmentId"
      @select="chooseDepartment"
    >
      <template #actions>
        <ElButton
          size="small"
          :disabled="dirty || saving || !canManageOrganization"
          @click="departmentMaintenance = true"
        >
          部门管理
        </ElButton>
      </template>
      <template #footer>部门只做分类，不自动授予权限。车间与工序范围保持独立。</template>
    </RoleList>
    <RoleList
      class="access-role-list"
      title="岗位角色"
      :items="roleItems"
      :current="roleId"
      :empty-text="roleFilter ? '没有匹配的角色' : '此部门暂无角色'"
      @select="chooseRole"
    >
      <template #search>
        <ElInput
          v-model="roleQuery"
          aria-label="搜索角色"
          placeholder="搜索角色，回车确认"
          clearable
          @keyup.enter="roleFilter = roleQuery"
          @clear="roleFilter = ''"
        />
      </template>
      <template #footer>新角色默认未分类且无权限，分类不会改变原授权。</template>
    </RoleList>

    <section v-if="role" class="access-editor access-card">
      <header class="flex-y-center flex-wrap gap-8px px-16px py-10px">
        <h2 class="text-16px font-600">{{ role.display_name }}</h2>
        <StatusTag :tone="role.archived ? 'neutral' : 'done'" :label="role.archived ? '已停用' : '已启用'" />
        <div class="ml-auto flex flex-wrap gap-8px">
          <ElButton
            v-for="action in roleActions"
            :key="action.kind"
            class="ml-0!"
            :disabled="dirty || action.disabled"
            @click="dialogs.open(action.kind)"
          >
            {{ action.label }}
          </ElButton>
          <ElButton
            class="ml-0!"
            type="danger"
            plain
            :disabled="dirty || !canManageAccess"
            @click="requestDeletion('roles', [role])"
          >
            删除角色
          </ElButton>
        </div>
      </header>
      <PermissionMatrix />
      <footer class="flex-y-center gap-8px border-t-1 border-line border-solid px-16px py-10px">
        <span class="mr-auto text-secondary">
          {{ dirty ? `有 ${changes.length} 项未保存变更` : '当前配置已保存' }}
        </span>
        <ElButton :disabled="!dirty || saving" @click="resetDraft">撤销修改</ElButton>
        <ElButton
          type="primary"
          :disabled="!dirty || role.archived || saving || stale || !canManageAccess"
          @click="dialogs.open('review')"
        >
          查看变更并保存
        </ElButton>
      </footer>
    </section>
    <p v-else class="access-card p-48px text-center text-secondary">此部门暂无角色，可新建角色后调整所属部门。</p>
  </div>
</template>

<style scoped lang="scss">
.access-department-layout {
  display: grid;
  min-height: 0;
  flex: 1;
  gap: 12px;
  grid-template-columns: 184px 200px minmax(0, 1fr);
}

.access-card {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
