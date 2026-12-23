<script setup lang="ts">
import { useAccessContext } from '../access-context';

const { data, list, requestDeletion } = useAccessContext();
const { activeDepartments, canAdjustEmployees, canManageAccounts } = data;
const { selectedEmployees, batchEmployees, batchDepartments, batchRoles, batchRoleOptions } = list;
const { batchSaving, batchError, adjustSelectedEmployees } = list;
</script>

<template>
  <div class="flex-col gap-8px pb-10px pr-20px">
    <div class="employee-batch-toolbar flex-y-center flex-wrap gap-8px">
      <span>已选 {{ selectedEmployees.length }} 人</span>
      <template v-if="canAdjustEmployees">
        <ElSelect
          v-model="batchDepartments"
          class="w-170px!"
          multiple
          collapse-tags
          collapse-tags-tooltip
          filterable
          clearable
          placeholder="调整部门"
          aria-label="批量调整部门"
          :disabled="!selectedEmployees.length || batchSaving"
        >
          <ElOption
            v-for="department in activeDepartments"
            :key="department.id"
            :value="department.id"
            :label="department.unit_name"
          />
        </ElSelect>
        <ElSelect
          v-model="batchRoles"
          class="w-170px!"
          multiple
          collapse-tags
          collapse-tags-tooltip
          filterable
          clearable
          placeholder="调整角色"
          aria-label="批量调整角色"
          no-data-text="请先选择部门；所选部门需有可用角色"
          :disabled="!selectedEmployees.length || batchSaving"
        >
          <ElOption v-for="role in batchRoleOptions" :key="role.id" :value="role.id" :label="role.display_name" />
        </ElSelect>
        <ElButton type="primary" :disabled="!selectedEmployees.length || batchSaving" @click="adjustSelectedEmployees">
          {{ batchSaving ? '调整中…' : '调整' }}
        </ElButton>
      </template>
      <ElButton
        v-if="canManageAccounts"
        class="ml-0!"
        type="danger"
        plain
        :disabled="!selectedEmployees.length || batchSaving"
        @click="requestDeletion('employees', batchEmployees)"
      >
        删除所选
      </ElButton>
      <ElButton
        v-if="selectedEmployees.length"
        class="ml-0!"
        link
        :disabled="batchSaving"
        @click="selectedEmployees = []"
      >
        取消选择
      </ElButton>
      <span v-if="canAdjustEmployees && selectedEmployees.length" class="text-warning">
        点“调整”会用这里选的部门和角色覆盖原来的，留空就是清空。
      </span>
    </div>
    <ElAlert v-if="batchError" :title="batchError" type="error" :closable="false" show-icon />
  </div>
</template>
