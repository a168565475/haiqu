<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchAssistantIssues, fetchRoleNotes, updateAssistantIssue } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import MarkdownText from '@/components/common/markdown-text.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantIssue, AssistantIssueKind, AssistantRole, AssistantRoleNoteInput } from '@/types/assistant';
import RoleNoteDialog from './role-note-dialog.vue';

const kinds: Array<{ value: AssistantIssueKind; label: string }> = [
  { value: 'MISSING_TOOL', label: '缺工具' },
  { value: 'ALIAS', label: '听错叫法' },
  { value: 'DATA', label: 'ERP 数据没录' },
  { value: 'MODEL', label: '模型答错' },
  { value: 'NOT_AN_ISSUE', label: '答得没错' }
];
const issues = ref<AssistantIssue[]>([]);
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const onlyOpen = ref(false);
const current = ref<AssistantIssue | null>(null);
const visible = ref(false);
const form = reactive({ issue_kind: '' as AssistantIssueKind, issue_note: '', closed: false });
const rows = computed(() => issues.value.filter(issue => !onlyOpen.value || !issue.closed));

async function load() {
  loading.value = true;
  error.value = '';
  try {
    issues.value = await fetchAssistantIssues();
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '错题加载失败。' });
  } finally {
    loading.value = false;
  }
}

function open(row: unknown) {
  const issue = row as AssistantIssue;
  current.value = issue;
  Object.assign(form, { issue_kind: issue.issue_kind, issue_note: issue.issue_note, closed: issue.closed });
  visible.value = true;
}

async function save() {
  if (!current.value) return;
  saving.value = true;
  try {
    const saved = await updateAssistantIssue(current.value.id, { ...form });
    issues.value = issues.value.map(issue => (issue.id === saved.id ? saved : issue));
    visible.value = false;
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有保存成功，请再试一次。' }));
  } finally {
    saving.value = false;
  }
}

const roles = ref<AssistantRole[]>([]);
const noteVisible = ref(false);
const noteStart = ref<Partial<AssistantRoleNoteInput>>({});

/** 把这条错题写成岗位说明：岗位按提问人预选，备注当底稿 */
async function writeNote() {
  const issue = current.value;
  if (!issue) return;
  try {
    ({ roles: roles.value } = await fetchRoleNotes());
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '岗位没有读出来，请再试一次。' }));
    return;
  }
  const known = new Set(roles.value.map(role => role.id));
  noteStart.value = {
    text: form.issue_note.trim().slice(0, 200),
    role_ids: issue.roles.map(role => role.id).filter(id => known.has(id)),
    issue_id: issue.id
  };
  noteVisible.value = true;
}

onMounted(load);
</script>

<template>
  <div v-loading="loading" class="flex-col gap-12px">
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <PagePanel v-else title="员工标记答得不对的" flush>
      <template #actions><ElCheckbox v-model="onlyOpen" label="只看没处理的" /></template>
      <ElTable
        :data="rows"
        row-key="id"
        :empty-text="onlyOpen && issues.length ? '都处理完了' : '没有错题'"
        @row-click="open"
      >
        <ElTableColumn label="时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.reported_at) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="employee" label="员工" width="120" />
        <ElTableColumn prop="question" label="问题" min-width="240" show-overflow-tooltip />
        <ElTableColumn prop="report_note" label="哪里不对" min-width="200" show-overflow-tooltip />
        <ElTableColumn label="类别" width="140">
          <template #default="{ row }">{{ row.issue_kind_label || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <StatusTag :tone="row.closed ? 'done' : 'waiting'" :label="row.closed ? '已处理' : '待处理'" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="90">
          <template #default="{ row }"><ElButton link type="primary" @click.stop="open(row)">处理</ElButton></template>
        </ElTableColumn>
      </ElTable>
    </PagePanel>

    <AppWindowDialog v-model="visible" title="处理错题" :width="760" :height="560" destroy-on-close>
      <div v-if="current" class="flex-col gap-12px">
        <p class="whitespace-pre-wrap font-600">{{ current.question }}</p>
        <p class="text-secondary">
          查了：{{
            current.steps.map(step => [step.label, step.detail].filter(Boolean).join(' ')).join('；') || '没有查'
          }}
        </p>
        <MarkdownText v-if="current.answer" class="answer" :source="current.answer" />
        <p v-if="current.error" class="text-danger">{{ current.error }}</p>
        <p v-if="current.unverified.length" class="text-warning">对不上来源：{{ current.unverified.join('、') }}</p>
        <p v-if="current.report_note">员工说：{{ current.report_note }}</p>
        <ElForm label-width="80px" :disabled="saving">
          <ElFormItem label="类别">
            <ElSelect v-model="form.issue_kind" class="w-240px!" placeholder="选一类" clearable value-on-clear="">
              <ElOption v-for="kind in kinds" :key="kind.value" :label="kind.label" :value="kind.value" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="备注">
            <ElInput v-model="form.issue_note" type="textarea" :rows="3" maxlength="500" />
          </ElFormItem>
          <ElFormItem label="状态"><ElCheckbox v-model="form.closed" label="已处理" /></ElFormItem>
        </ElForm>
      </div>
      <template #footer>
        <ElButton class="mr-auto" :disabled="saving" @click="writeNote">加进岗位说明</ElButton>
        <ElButton @click="visible = false">取消</ElButton>
        <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
      </template>
    </AppWindowDialog>
    <RoleNoteDialog v-model="noteVisible" :note="null" :roles="roles" :start="noteStart" />
  </div>
</template>

<style scoped lang="scss">
.answer {
  padding: 8px 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: 5px;
}
</style>
