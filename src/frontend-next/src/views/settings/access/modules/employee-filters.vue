<script setup lang="ts">
import ListFilters from '@/components/list/list-filters.vue';
import ListSearch from '@/components/list/list-search.vue';
import { useAccessContext } from '../access-context';

const { list } = useAccessContext();
const { employeeQuery, employeeStatus, accountFilter, employeeRoleFilter, employeeRoleIdFilter } = list;
const { wecomDepartmentFilter, wecomDepartmentOptions, employeeRoleOptions, clearFilters, search } = list;
</script>

<template>
  <ListFilters label="筛选员工" data-testid="employee-filters" @search="search" @reset="clearFilters">
    <ListSearch v-model="employeeQuery" label="搜索员工" placeholder="姓名、编码、账号、部门或车间" @search="search" />
    <ElSelect v-model="employeeStatus" aria-label="员工状态筛选">
      <ElOption value="all" label="全部员工状态" />
      <ElOption value="ACTIVE" label="在职" />
      <ElOption value="INACTIVE" label="停用" />
      <ElOption value="LEFT" label="离职" />
    </ElSelect>
    <ElSelect v-model="accountFilter" aria-label="账号状态">
      <ElOption value="all" label="全部账号状态" />
      <ElOption value="active" label="已启用" />
      <ElOption value="inactive" label="已停用" />
      <ElOption value="none" label="未建账号" />
    </ElSelect>
    <ElSelect v-model="employeeRoleFilter" aria-label="角色分配筛选">
      <ElOption value="all" label="全部角色分配" />
      <ElOption value="unassigned" label="未分配角色" />
      <ElOption value="assigned" label="已分配角色" />
    </ElSelect>
    <ElSelect v-model="wecomDepartmentFilter" class="w-164px!" filterable aria-label="企业微信部门筛选">
      <ElOption value="all" label="全部企业微信部门" />
      <ElOption value="none" label="未分配企业微信部门" />
      <ElOption v-for="item in wecomDepartmentOptions" :key="item.id" :value="item.id" :label="item.name" />
    </ElSelect>
    <ElSelect v-model="employeeRoleIdFilter" filterable aria-label="角色筛选">
      <ElOption value="all" label="全部角色" />
      <ElOption
        v-for="role in employeeRoleOptions"
        :key="role.id"
        :value="role.id"
        :label="`${role.display_name}${role.archived ? '（已停用）' : ''}`"
      />
    </ElSelect>
  </ListFilters>
</template>
