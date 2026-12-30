<script setup lang="ts">
import { computed } from 'vue';
import { useAccessContext } from '../access-context';

/** 和销售团队有关的窗口内容 */
const { data, dialogs, team } = useAccessContext();
const { saving, businessEmployees, employees, teamName } = data;
const { dialog, form } = dialogs;

/** 在别的团队的也列出来，写明在哪，选了就转过来；已经在本团队的一直列着，离职了也能移出 */
const candidates = computed(() => {
  const members = new Set(team.value?.member_ids);
  const others = businessEmployees.value.filter(item => !members.has(item.id) && item.id !== team.value?.manager_id);
  return [...employees.value.filter(item => members.has(item.id)), ...others].map(item => ({
    id: item.id,
    label:
      item.team_id && item.team_id !== team.value?.id
        ? `${item.display_name}（现在在${teamName(item.team_id)}）`
        : item.display_name
  }));
});
/** 从别的团队转过来的，保存前说清楚 */
const moving = computed(() =>
  candidates.value.filter(item => item.label.includes('现在在') && form.memberIds.includes(item.id))
);
</script>

<template>
  <template v-if="dialog === 'teamStatus'">
    <p>确认{{ team?.is_active ? '停用' : '启用' }}“{{ team?.name }}”？</p>
    <p class="text-secondary">成员归属保留。停用团队不提供团队范围，个人及其他有效授权仍保留。</p>
  </template>

  <template v-else-if="dialog === 'members'">
    <ElFormItem label="团队成员">
      <ElSelect
        v-model="form.memberIds"
        class="member-select"
        multiple
        filterable
        placeholder="请选择业务部员工"
        aria-label="销售团队成员"
        :disabled="saving"
      >
        <ElOption v-for="item in candidates" :key="item.id" :value="item.id" :label="item.label" />
      </ElSelect>
    </ElFormItem>
    <p v-if="moving.length" class="text-secondary">{{ moving.length }} 人会从原来的团队转过来。</p>
  </template>

  <template v-else>
    <div class="field-grid">
      <ElFormItem label="团队名称"><ElInput v-model="form.name" maxlength="150" /></ElFormItem>
      <ElFormItem label="客户经理">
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
    <p v-if="dialog === 'editTeam' && form.managerId !== team?.manager_id" class="text-secondary">
      换了以后，团队的客户和订单归新经理看，{{ team?.manager_name }}看不到了。
    </p>
    <p v-else-if="dialog === 'newTeam'" class="text-secondary">团队身份不自动授予操作权限，请另行分配角色。</p>
  </template>
</template>

<style scoped>
/* 窗口里的下拉统一是一行高，选的人多了要能撑开 */
.member-select :deep(.el-select__wrapper.el-select__wrapper) {
  height: auto !important;
}
</style>
