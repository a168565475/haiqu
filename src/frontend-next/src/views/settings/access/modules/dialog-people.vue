<script setup lang="ts">
import { useAccessContext } from '../access-context';

/** 和员工有关的窗口内容：改名、分配角色、账号 */
const { data, dialogs } = useAccessContext();
const { saving, activeEmployees } = data;
const { dialog, form, subject, assignableRoles, retainedRoles } = dialogs;
</script>

<template>
  <ElFormItem v-if="dialog === 'employeeName'" label="姓名">
    <ElInput v-model="form.name" class="w-240px!" aria-label="员工姓名" maxlength="150" :disabled="saving" />
  </ElFormItem>

  <template v-else-if="dialog === 'assign'">
    <p>员工：{{ subject?.display_name }}。所属部门：{{ subject?.department || '未分配' }}。</p>
    <p v-if="!subject?.department_ids?.length" class="text-warning">请先设置员工部门，再分配对应部门的角色。</p>
    <p v-else-if="!assignableRoles.length" class="text-warning">
      员工所属部门暂无角色，请先在角色与权限中设置角色所属部门。
    </p>
    <div class="access-check-grid">
      <label v-for="item in assignableRoles" :key="item.id">
        <input v-model="form.roleIds" type="checkbox" :value="item.id" :disabled="item.archived" />
        {{ item.display_name }}{{ item.archived ? '（已停用）' : '' }}
      </label>
    </div>
    <p v-if="retainedRoles.length" class="text-secondary">
      已分配的其他部门角色：{{ retainedRoles.map(item => item.display_name).join('、') }}（本次保留）。
    </p>
    <p class="text-secondary">可选择所属部门的多个角色，各操作范围分别合并。</p>
  </template>

  <template v-else-if="dialog === 'account'">
    <div class="field-grid">
      <ElFormItem label="员工">
        <ElSelect v-model="form.employeeId" filterable placeholder="请选择现有员工" aria-label="创建账号员工">
          <ElOption
            v-for="employee in activeEmployees.filter(item => !item.username)"
            :key="employee.id"
            :value="employee.id"
            :label="`${employee.display_name} · ${employee.employee_code}`"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="登录账号">
        <ElInput v-model="form.username" autocomplete="off" maxlength="150" />
      </ElFormItem>
      <ElFormItem label="初始密码">
        <ElInput v-model="form.password" type="password" autocomplete="new-password" maxlength="128" />
      </ElFormItem>
    </div>
    <p class="text-secondary">不新建员工档案。账号创建后按该员工已分配的角色使用权限。</p>
  </template>

  <template v-else-if="dialog === 'username'">
    <p>员工：{{ subject?.display_name }}（{{ subject?.username }}）</p>
    <ElFormItem label="登录名">
      <ElInput
        v-model="form.username"
        class="w-240px!"
        aria-label="登录名"
        autocomplete="off"
        maxlength="150"
        :disabled="saving"
      />
    </ElFormItem>
  </template>

  <template v-else-if="dialog === 'password'">
    <p>员工：{{ subject?.display_name }}（{{ subject?.username }}）</p>
    <ElFormItem label="新密码">
      <ElInput v-model="form.password" class="w-240px!" type="password" autocomplete="new-password" maxlength="128" />
    </ElFormItem>
    <p class="text-secondary">保存后，原密码和原有登录会话失效，员工需重新登录。</p>
  </template>

  <template v-else-if="dialog === 'status'">
    <p>确认{{ subject?.account_active ? '停用' : '启用' }} {{ subject?.display_name }} 的登录账号？</p>
    <p class="text-secondary">停用会阻止后续访问，已分配角色和业务归属保留。</p>
  </template>
</template>
