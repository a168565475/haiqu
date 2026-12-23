<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useAccessContext } from '../access-context';
import RoleList from './role-list.vue';

const { data, dialogs, teamId, team, teamMembers } = useAccessContext();
const { teams, roleNames } = data;

const teamItems = computed(() =>
  teams.value.map(item => ({ id: item.id, name: item.name, note: item.is_active ? '' : '已停用' }))
);
</script>

<template>
  <div class="team-layout">
    <RoleList
      class="access-role-list"
      title="销售团队"
      :items="teamItems"
      :current="teamId"
      empty-text="暂无团队"
      @select="teamId = $event"
    >
      <template #footer>成员来自业务部，一人只加入一个团队。暂不支持直接换团队。</template>
    </RoleList>
    <PagePanel
      v-if="team"
      :title="team.name"
      :note="`客户经理：${team.manager_name} · ${team.member_ids.length} 位成员`"
      flush
    >
      <template #actions>
        <StatusTag :tone="team.is_active ? 'done' : 'neutral'" :label="team.is_active ? '已启用' : '已停用'" />
        <ElButton @click="dialogs.open('editTeam')">修改名称</ElButton>
        <ElButton @click="dialogs.open('teamStatus')">{{ team.is_active ? '停用团队' : '启用团队' }}</ElButton>
        <ElButton type="primary" :disabled="!team.is_active" @click="dialogs.open('members')">
          ＋ 添加未分组成员
        </ElButton>
      </template>
      <p class="px-16px py-10px text-secondary">查看范围取自团队成员的业务归属，编辑、删除及审批需在角色中另外授权。</p>
      <ElTable :data="teamMembers" row-key="id" empty-text="暂无成员，请添加尚未分组的员工。">
        <ElTableColumn prop="display_name" label="成员" min-width="140" />
        <ElTableColumn label="所属部门" min-width="160">
          <template #default="{ row }">{{ row.department || '未分配部门' }}</template>
        </ElTableColumn>
        <ElTableColumn label="角色" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ roleNames(row).join('、') || '未分配角色' }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <StatusTag
              :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
              :label="row.status === 'ACTIVE' ? '在职' : '非在职'"
            />
          </template>
        </ElTableColumn>
      </ElTable>
    </PagePanel>
    <p v-else class="p-48px text-center text-secondary">暂无团队，请新建销售团队。</p>
  </div>
</template>

<style scoped lang="scss">
.team-layout {
  display: grid;
  min-height: 0;
  flex: 1;
  align-items: start;
  gap: 12px;
  grid-template-columns: 220px minmax(0, 1fr);
}

.access-role-list {
  max-height: 100%;
}
</style>
