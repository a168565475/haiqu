<script setup lang="ts">
import PermissionCell from '@/components/access/PermissionCell.vue';
import { useAccessContext } from '../access-context';

/** 和角色有关的窗口内容：资料、部门、停用、变更核对、专项操作、指定范围 */
const { data, text, dialogs, roleGrants } = useAccessContext();
const { employees, departmentList } = data;
const { dialog, form, scopeCode, scopeSelection, scopeResourceName, resourceOptions } = dialogs;
const { role, roleId, grants, changes, specialEntries, grantsDisabled } = roleGrants;
</script>

<template>
  <template v-if="dialog === 'resources'">
    <p class="font-600">{{ text.permissionLabel(scopeCode) }}</p>
    <p class="text-secondary">
      选择此操作可访问的{{ scopeResourceName }}，其他操作独立配置。未选择任何资源时，此授权不提供访问范围。
    </p>
    <div class="access-check-grid">
      <label v-for="option in resourceOptions" :key="option.id">
        <input v-model="scopeSelection" type="checkbox" :value="option.id" />
        {{ option.name }}{{ option.active ? '' : '（已停用）' }}
      </label>
    </div>
    <p v-if="!resourceOptions.length" class="text-secondary">暂无可选资源</p>
  </template>

  <template v-else-if="dialog === 'roleDepartment'">
    <p>角色：{{ role?.display_name }}</p>
    <ElFormItem label="所属部门">
      <ElSelect
        v-model="form.departmentId"
        class="w-240px!"
        filterable
        :empty-values="[null, undefined]"
        placeholder="请选择所属部门"
        aria-label="所属部门"
      >
        <ElOption value="" label="未分类" />
        <ElOption
          v-for="item in departmentList"
          :key="item.id"
          :value="item.id"
          :label="`${item.unit_name}${item.status === 'INACTIVE' ? '（已停用）' : ''}`"
          :disabled="item.status !== 'ACTIVE'"
        />
      </ElSelect>
    </ElFormItem>
    <p class="text-secondary">只调整分类，原有操作权限、车间/工序范围和员工兼岗保持不变。</p>
  </template>

  <template v-else-if="dialog === 'archiveRole' && role">
    <p>确认{{ role.archived ? '启用' : '停用' }}“{{ role.display_name }}”？</p>
    <p class="text-secondary">
      影响
      {{ role.assigned_employee_count }}
      名当前分配此角色的员工。停用后此角色不再提供授权，其他角色与旧授权仍独立生效。
    </p>
  </template>

  <template v-else-if="dialog === 'review'">
    <p>
      <strong>{{ role?.display_name }}</strong>
      · {{ changes.length }} 项变化 · 影响
      {{ employees.filter(employee => employee.role_ids.includes(roleId)).length }} 名员工
    </p>
    <ElTable :data="changes" row-key="label" max-height="420">
      <ElTableColumn prop="label" label="权限" min-width="200" />
      <ElTableColumn prop="before" label="原来" min-width="160" />
      <ElTableColumn prop="after" label="改为" min-width="160" />
    </ElTable>
  </template>

  <template v-else-if="dialog === 'special'">
    <div v-for="entry in specialEntries" :key="entry.code" class="access-special-row">
      <span>{{ entry.action_name }}</span>
      <PermissionCell
        :entry="entry"
        :grants="grants"
        :disabled="grantsDisabled"
        @change="dialogs.updateGrant"
        @configure="dialogs.configureScope"
      />
    </div>
    <p class="text-secondary">专项操作的修改将在角色页统一确认保存。</p>
  </template>

  <template v-else>
    <ElFormItem label="角色名称">
      <ElInput v-model="form.name" class="w-240px!" maxlength="150" />
    </ElFormItem>
    <ElFormItem label="角色说明">
      <ElInput v-model="form.description" type="textarea" :rows="3" maxlength="5000" />
    </ElFormItem>
    <p class="text-secondary">
      {{
        dialog === 'copyRole'
          ? '仅复制授权配置，不复制员工或账号。'
          : '新角色默认未分类且无权限，创建后可调整部门并逐项配置。'
      }}
    </p>
  </template>
</template>

<style scoped lang="scss">
.access-special-row {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--erp-color-border-subtle);
}
</style>
