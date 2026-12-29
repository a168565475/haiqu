<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { AccessEmployee } from '@/types/access';
import EmployeeDirectoryLayout from '@/views/employees/EmployeeDirectoryLayout.vue';
import { useAccessContext } from '../access-context';
import { accountStatusTag, employeeStatusTag, lastLoginText, loginCountText } from '../employee-text';
import EmployeeBatch from './employee-batch.vue';
import EmployeeFilters from './employee-filters.vue';

type ActionKey =
  'assign' | 'effective' | 'departments' | 'employeeName' | 'account' | 'username' | 'password' | 'status' | 'delete';

const page = useAccessContext();
const { data, list, dialogs, load, mappingOpen, departmentEmployee, readEmployees, requestDeletion } = page;
const { loading, error, canManageAccess, canManageAccounts, canCreateAccount, canManageOrganization } = data;
const { canSelectEmployees, roleNames, teamName } = data;
const { employeeDepartment, departmentOptions, activeLabel, employeeRows, filteredEmployees } = list;
const { employeePage, employeePageSize, selectedEmployees, batchSaving, pageSelected, selectPage } = list;

const loginCountNote = '自统一登录记录启用后累计，不含此前未记录的历史次数';

function accountActions(employee: AccessEmployee) {
  if (!employee.username) {
    return [
      {
        key: 'account' as const,
        label: '创建账号',
        disabled: employee.status !== 'ACTIVE' || !canCreateAccount.value
      }
    ];
  }
  const disabled = employee.account_protected || !canManageAccounts.value;
  return [
    { key: 'username' as const, label: '设置登录名', disabled },
    { key: 'password' as const, label: '重置密码', disabled },
    { key: 'status' as const, label: employee.account_active ? '停用' : '启用', disabled }
  ];
}

function rowActions(employee: AccessEmployee) {
  const left = employee.status !== 'ACTIVE';
  return [
    { key: 'assign' as const, label: '分配角色', disabled: left || !canManageAccess.value },
    { key: 'effective' as const, label: '有效权限' },
    { key: 'departments' as const, label: '部门管理', disabled: left || !canManageOrganization.value },
    ...(canManageOrganization.value ? [{ key: 'employeeName' as const, label: '修改姓名' }] : []),
    ...accountActions(employee),
    ...(canManageAccounts.value ? [{ key: 'delete' as const, label: '删除', danger: true, divided: true }] : [])
  ];
}

function runAction(key: ActionKey, employee: AccessEmployee) {
  if (key === 'effective') dialogs.showEffective(employee);
  else if (key === 'departments') departmentEmployee.value = employee;
  else if (key === 'delete') requestDeletion('employees', [employee]);
  else dialogs.open(key, employee);
}

const rowClass = ({ row }: { row: AccessEmployee }) => (selectedEmployees.value.includes(row.id) ? 'selected' : '');
</script>

<template>
  <ListPage title="员工" class="employee-panel">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load()">刷新员工</ElButton>
      <ElButton v-if="canManageOrganization" class="ml-0!" @click="mappingOpen = true">部门映射</ElButton>
      <ElButton v-if="canManageAccounts && canManageOrganization" class="ml-0!" @click="readEmployees(true)">
        按映射补充部门
      </ElButton>
      <ElButton v-if="canCreateAccount" class="ml-0!" @click="dialogs.open('account')">创建账号</ElButton>
      <ElButton v-if="canManageAccounts" class="ml-0!" type="primary" @click="readEmployees()">从企业微信读取</ElButton>
    </template>
    <template #filters><EmployeeFilters /></template>

    <EmployeeDirectoryLayout v-model="employeeDepartment" class="directory" :options="departmentOptions">
      <div class="min-h-0 min-w-0 flex-col">
        <EmployeeBatch v-if="canSelectEmployees" />
        <ListTable
          class="employee-table"
          :rows="employeeRows"
          :total="filteredEmployees.length"
          :page="employeePage"
          :page-size="employeePageSize"
          :loading="loading"
          :error="error"
          error-title="暂时无法加载权限管理"
          :row-class-name="rowClass"
          @retry="load()"
          @update:page="employeePage = $event"
          @update:page-size="employeePageSize = $event"
        >
          <ElTableColumn v-if="canSelectEmployees" width="48" fixed="left">
            <template #header>
              <input
                type="checkbox"
                aria-label="选择本页员工"
                :disabled="batchSaving"
                :checked="pageSelected"
                @change="selectPage(($event.target as HTMLInputElement).checked)"
              />
            </template>
            <template #default="{ row }">
              <input
                v-model="selectedEmployees"
                type="checkbox"
                :disabled="batchSaving"
                :value="row.id"
                :aria-label="`选择员工 ${row.employee_code}`"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn label="姓名" min-width="110" fixed="left" show-overflow-tooltip>
            <template #default="{ row }">
              <strong class="font-500" :data-employee-id="row.id">{{ row.display_name }}</strong>
            </template>
          </ElTableColumn>
          <ElTableColumn label="已分配角色" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">
              <div class="access-role-tags ellipsis-text">
                <StatusTag
                  v-for="name in roleNames(row)"
                  :key="name"
                  class="access-tag mr-4px"
                  tone="neutral"
                  :label="name"
                />
                <span v-if="!roleNames(row).length" class="text-secondary">未分配角色</span>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn label="销售团队" min-width="110" show-overflow-tooltip>
            <template #default="{ row }">{{ teamName(row.team_id) }}</template>
          </ElTableColumn>
          <ElTableColumn label="员工状态" width="92">
            <template #default="{ row }"><StatusTag v-bind="employeeStatusTag(row.status)" /></template>
          </ElTableColumn>
          <ElTableColumn label="账号状态" width="92">
            <template #default="{ row }"><StatusTag v-bind="accountStatusTag(row)" /></template>
          </ElTableColumn>
          <ElTableColumn label="登录方式" width="92">
            <template #default="{ row }">{{ row.username ? '账号密码' : '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="最后登录时间" width="150">
            <template #default="{ row }">
              <span class="employee-last-login">{{ lastLoginText(row) }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn width="92" align="right">
            <template #header><span :title="loginCountNote">登录次数</span></template>
            <template #default="{ row }">
              <span class="employee-login-count" :title="loginCountNote">{{ loginCountText(row) }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <RowActions
                :label="`${row.employee_code} 选择操作`"
                :actions="rowActions(row)"
                @select="runAction($event, row)"
              />
            </template>
          </ElTableColumn>
          <template #empty>{{ activeLabel }}没有符合条件的员工</template>
        </ListTable>
      </div>
    </EmployeeDirectoryLayout>
  </ListPage>
</template>

<style scoped lang="scss">
.employee-panel {
  flex: 1;

  input[type='checkbox'] {
    accent-color: var(--erp-color-brand);
  }

  .directory {
    padding-left: 12px;
    border-top: 1px solid var(--erp-color-border);
    padding-top: 10px;
  }

  :deep(.el-table__row.selected td.el-table__cell) {
    background: var(--erp-color-selected);
  }
}
</style>
