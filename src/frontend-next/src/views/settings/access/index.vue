<script setup lang="ts">
import PageState from '@/components/page/page-state.vue';
import DeleteManagementDialog from '@/components/access/DeleteManagementDialog.vue';
import DepartmentMaintenanceDialog from '@/components/access/DepartmentMaintenanceDialog.vue';
import EmployeeDepartmentsDialog from '@/components/access/EmployeeDepartmentsDialog.vue';
import DepartmentMappingDialog from '@/views/employees/DepartmentMappingDialog.vue';
import EmployeeDirectoryDialog from '@/views/employees/EmployeeDirectoryDialog.vue';
import { provideAccessPage } from './access-context';
import AccessDialog from './modules/access-dialog.vue';
import EmployeePanel from './modules/employee-panel.vue';
import HistoryPanel from './modules/history-panel.vue';
import RolePanel from './modules/role-panel.vue';
import TeamPanel from './modules/team-panel.vue';
import { useAccessPage } from './use-access-page';

const props = defineProps<{ employeesOnly?: boolean }>();
const employeeDepartment = defineModel<string>('employeeDepartment', { default: 'all' });

const page = useAccessPage(props.employeesOnly, employeeDepartment);
provideAccessPage(page);
const { data, dialogs, roleGrants, tab, tabs, load, changeTab, canClose } = page;
const { permitted, canManageAccess, canManageAccounts, canManageOrganization } = data;
const { loading, saving, error, stale, departments, roles } = data;
const { dirty } = roleGrants;
const { directoryOpen, fillDepartmentMode, mappingOpen, departmentMaintenance, departmentEmployee } = page;
const { deleteKind, deleteItems, deleted, readEmployees } = page;
defineExpose({ canClose });
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-12px" :aria-label="employeesOnly ? '员工' : '权限管理'">
    <div v-if="!permitted" class="flex-col-center flex-1 gap-8px bg-surface p-32px">
      <h1 class="text-16px font-600">无权限管理权限</h1>
      <p class="text-secondary">当前账号不能查看或维护授权，请联系 admin。</p>
    </div>
    <template v-else-if="employeesOnly"><EmployeePanel /></template>
    <template v-else>
      <header class="flex-y-center gap-12px">
        <h1 class="text-20px font-600 leading-28px">权限管理</h1>
        <span class="text-secondary">{{ roles.length }} 个角色</span>
        <ElButton
          v-if="!error && canManageAccess && tab !== 'history'"
          class="ml-auto"
          type="primary"
          :disabled="loading || saving || dirty"
          @click="dialogs.open(tab === 'roles' ? 'newRole' : 'newTeam')"
        >
          {{ tab === 'roles' ? '＋ 新建角色' : '＋ 新建团队' }}
        </ElButton>
      </header>
      <nav class="access-tabs" aria-label="权限管理分区">
        <button
          v-for="item in tabs"
          :key="item.id"
          type="button"
          :class="{ active: tab === item.id }"
          :aria-current="tab === item.id ? 'page' : undefined"
          :disabled="loading || saving"
          @click="changeTab(item.id)"
        >
          {{ item.name }}
        </button>
      </nav>
      <PageState
        class="min-h-0 flex-col flex-1 gap-12px h-auto!"
        :loading="loading"
        :error="error"
        error-title="暂时无法加载权限管理"
        @retry="load()"
      >
        <ElAlert v-if="stale" type="warning" :closable="false" title="配置版本已变化，请重新加载后核对。">
          <ElButton size="small" @click="load()">丢弃本页修改并重新加载</ElButton>
        </ElAlert>
        <RolePanel v-if="tab === 'roles'" />
        <TeamPanel v-else-if="tab === 'teams'" />
        <HistoryPanel v-else />
      </PageState>
    </template>

    <DepartmentMaintenanceDialog v-model="departmentMaintenance" :departments="departments" @saved="load(true)" />
    <EmployeeDirectoryDialog
      v-if="canManageAccounts"
      v-model="directoryOpen"
      :initial-apply-departments="fillDepartmentMode"
      @saved="load(true)"
    />
    <DepartmentMappingDialog
      v-if="canManageOrganization"
      v-model="mappingOpen"
      @apply-departments="readEmployees(true)"
    />
    <DeleteManagementDialog
      v-if="deleteItems.length"
      :kind="deleteKind"
      :items="deleteItems"
      @close="deleteItems = []"
      @deleted="deleted"
    />
    <EmployeeDepartmentsDialog
      :employee="departmentEmployee"
      :departments="departments"
      @close="departmentEmployee = undefined"
      @saved="load(true)"
    />
    <AccessDialog />
  </section>
</template>

<style lang="scss" src="./access-dialogs.scss"></style>

<style scoped lang="scss">
.access-tabs {
  display: flex;
  flex: none;
  gap: 24px;
  border-bottom: 1px solid var(--erp-color-border);

  button {
    padding: 6px 2px;
    border-bottom: 2px solid transparent;
    color: var(--erp-color-text-secondary);
    background: transparent;
    font-size: 14px;

    &.active {
      border-color: var(--erp-color-brand);
      color: var(--erp-color-selected-text);
      font-weight: 600;
    }
  }
}
</style>
