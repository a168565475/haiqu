<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { fetchRoleNotes } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantRole, AssistantRoleNote, AssistantRoleNoteStatus } from '@/types/assistant';
import RoleNoteDialog from './role-note-dialog.vue';

const tones: Record<AssistantRoleNoteStatus, StatusTone> = {
  PROPOSED: 'waiting',
  APPROVED: 'done',
  REJECTED: 'neutral',
  DISABLED: 'neutral'
};
const actions: Record<AssistantRoleNoteStatus, string> = {
  PROPOSED: '审核',
  APPROVED: '修改',
  REJECTED: '启用',
  DISABLED: '启用'
};
const notes = ref<AssistantRoleNote[]>([]);
const roles = ref<AssistantRole[]>([]);
const loading = ref(false);
const error = ref('');
const roleId = ref('');
const visible = ref(false);
const current = ref<AssistantRoleNote | null>(null);
const shown = computed(() =>
  notes.value.filter(note => !roleId.value || note.everyone || note.roles.some(role => role.id === roleId.value))
);

const asNote = (row: unknown) => row as AssistantRoleNote;
const content = ({ phrase, text }: AssistantRoleNote) => (phrase ? `${phrase} = ${text}` : text);
const owners = (note: AssistantRoleNote) => (note.everyone ? '所有岗位' : note.roles.map(role => role.name).join('、'));

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await fetchRoleNotes();
    notes.value = data.rows;
    roles.value = data.roles;
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '岗位知识加载失败。' });
  } finally {
    loading.value = false;
  }
}

function open(note: AssistantRoleNote | null) {
  current.value = note;
  visible.value = true;
}

onMounted(load);
</script>

<template>
  <div v-loading="loading" class="flex-col gap-14px">
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <PagePanel v-else title="岗位知识" note="同一个岗位的人问，智能体都按这些来查、来答" flush>
      <template #actions>
        <ElSelect
          v-model="roleId"
          class="w-180px!"
          clearable
          filterable
          placeholder="全部岗位"
          aria-label="按岗位看"
          value-on-clear=""
        >
          <ElOption v-for="role in roles" :key="role.id" :label="role.name" :value="role.id" />
        </ElSelect>
        <ElButton type="primary" :icon="Plus" @click="open(null)">新增</ElButton>
      </template>
      <ElTable :data="shown" row-key="id" empty-text="还没有岗位知识">
        <ElTableColumn label="内容" min-width="320">
          <template #default="{ row }">
            <span class="[overflow-wrap:anywhere]">{{ content(asNote(row)) }}</span>
            <p v-if="row.hint && ['PROPOSED', 'APPROVED'].includes(row.status)" class="text-12px text-warning">
              {{ row.hint }}
            </p>
            <p v-if="row.seen && row.status === 'PROPOSED'" class="text-12px text-secondary">{{ row.seen }}</p>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="kind_label" label="类型" width="100" />
        <ElTableColumn label="岗位" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ owners(asNote(row)) }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <StatusTag :tone="tones[row.status as AssistantRoleNoteStatus]" :label="row.status_label" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="提出人" width="110">
          <template #default="{ row }">{{ row.kind === 'WAY' ? '程序' : row.proposer || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="审核" min-width="210">
          <template #default="{ row }">
            {{ row.reviewed_at ? `${row.reviewer} ${formatDateTime(row.reviewed_at)}` : '—' }}
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <ElButton link type="primary" @click="open(asNote(row))">
              {{ actions[row.status as AssistantRoleNoteStatus] }}
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </PagePanel>
    <RoleNoteDialog v-model="visible" :note="current" :roles="roles" @saved="load" />
  </div>
</template>
