<script setup lang="ts">
import { computed } from 'vue';
import { useAccessContext } from '../access-context';

/** 和销售团队有关的窗口内容 */
const { data, dialogs, team } = useAccessContext();
const { saving, businessEmployees } = data;
const { dialog, form } = dialogs;

const salesTeamCandidates = computed(() => businessEmployees.value.filter(employee => !employee.team_id));
</script>

<template>
  <template v-if="dialog === 'teamStatus'">
    <p>确认{{ team?.is_active ? '停用' : '启用' }}“{{ team?.name }}”？</p>
    <p class="text-secondary">成员归属保留。停用团队不提供团队范围，个人及其他有效授权仍保留。</p>
  </template>

  <ElFormItem v-else-if="dialog === 'members'" label="业务部员工">
    <ElSelect
      v-model="form.memberIds"
      class="w-320px!"
      multiple
      filterable
      collapse-tags
      collapse-tags-tooltip
      placeholder="请选择业务部员工"
      aria-label="销售团队成员"
      no-data-text="暂无未分组的业务部在职员工"
      :disabled="saving"
    >
      <ElOption
        v-for="employee in salesTeamCandidates"
        :key="employee.id"
        :value="employee.id"
        :label="employee.display_name"
      />
    </ElSelect>
  </ElFormItem>

  <template v-else>
    <div class="field-grid">
      <ElFormItem label="团队名称"><ElInput v-model="form.name" maxlength="150" /></ElFormItem>
      <ElFormItem v-if="dialog === 'newTeam'" label="客户经理">
        <ElSelect v-model="form.managerId" filterable placeholder="请选择在职员工" aria-label="客户经理">
          <ElOption
            v-for="employee in businessEmployees"
            :key="employee.id"
            :value="employee.id"
            :label="employee.department ? `${employee.display_name} · ${employee.department}` : employee.display_name"
          />
        </ElSelect>
      </ElFormItem>
    </div>
    <p class="text-secondary">团队身份不自动授予操作权限，请另行分配角色。</p>
  </template>
</template>
