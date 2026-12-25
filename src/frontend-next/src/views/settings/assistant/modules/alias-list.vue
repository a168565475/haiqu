<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus } from '@element-plus/icons-vue';
import { addCompanyAlias, deleteCompanyAlias, fetchCompanyAliases, reviewCompanyAlias } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantCompanyAlias } from '@/types/assistant';

const aliases = ref<AssistantCompanyAlias[]>([]);
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const visible = ref(false);
const current = ref<AssistantCompanyAlias | null>(null);
const form = reactive({ phrase: '', meaning: '' });
const waiting = computed(() => current.value?.status === 'PROPOSED');
const title = computed(() => {
  if (!current.value) return '新增公司叫法';
  return waiting.value ? '审核叫法' : '修改公司叫法';
});

async function load() {
  loading.value = true;
  error.value = '';
  try {
    aliases.value = await fetchCompanyAliases();
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '公司叫法加载失败。' });
  } finally {
    loading.value = false;
  }
}

function open(alias: AssistantCompanyAlias | null) {
  current.value = alias;
  Object.assign(form, { phrase: alias?.phrase ?? '', meaning: alias?.meaning ?? '' });
  visible.value = true;
}

/** 保存、通过、不通过、删除都走这里：做完重新取一遍列表 */
async function run(action: () => Promise<unknown>, fallback: string) {
  saving.value = true;
  try {
    await action();
    visible.value = false;
    await load();
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback }));
  } finally {
    saving.value = false;
  }
}

function save() {
  const alias = current.value;
  return run(
    () => (alias ? reviewCompanyAlias(alias.id, { approve: true, ...form }) : addCompanyAlias({ ...form })),
    '没有保存成功，请再试一次。'
  );
}

function reject() {
  const alias = current.value;
  if (alias) run(() => reviewCompanyAlias(alias.id, { approve: false }), '没有提交成功，请再试一次。');
}

async function remove(alias: AssistantCompanyAlias) {
  try {
    await ElMessageBox.confirm(`删除“${alias.phrase} = ${alias.meaning}”？全厂都不再认得这个叫法。`, '删除公司叫法', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    });
  } catch {
    return;
  }
  await run(() => deleteCompanyAlias(alias.id), '没有删除成功，请再试一次。');
}

onMounted(load);
</script>

<template>
  <div v-loading="loading" class="flex-col gap-14px">
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <PagePanel v-else title="公司叫法" flush>
      <template #actions><ElButton type="primary" :icon="Plus" @click="open(null)">新增叫法</ElButton></template>
      <ElTable :data="aliases" row-key="id" empty-text="还没有公司叫法">
        <ElTableColumn prop="phrase" label="叫法" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="meaning" label="ERP 里的名称" min-width="220" show-overflow-tooltip />
        <ElTableColumn label="状态" width="130">
          <template #default="{ row }">
            <StatusTag :tone="row.status === 'PROPOSED' ? 'waiting' : 'done'" :label="row.status_label" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="提出人" width="120">
          <template #default="{ row }">{{ row.proposer || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="审核" min-width="230">
          <template #default="{ row }">
            {{ row.reviewed_at ? `${row.reviewer} ${formatDateTime(row.reviewed_at)}` : '—' }}
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="140">
          <template #default="{ row }">
            <ElButton link type="primary" @click="open(row as AssistantCompanyAlias)">
              {{ row.status === 'PROPOSED' ? '审核' : '修改' }}
            </ElButton>
            <ElButton v-if="row.status === 'APPROVED'" link type="danger" @click="remove(row as AssistantCompanyAlias)">
              删除
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </PagePanel>

    <AppWindowDialog v-model="visible" :title="title" :width="520" :height="320" destroy-on-close>
      <ElForm label-width="110px" :disabled="saving" @submit.prevent="save">
        <ElFormItem label="叫法" required><ElInput v-model="form.phrase" maxlength="30" /></ElFormItem>
        <ElFormItem label="ERP 里的名称" required><ElInput v-model="form.meaning" maxlength="60" /></ElFormItem>
        <p class="text-secondary">全厂用智能体的人都会看到这条，不要写客户名、价格和电话。</p>
      </ElForm>
      <template #footer>
        <ElButton @click="visible = false">取消</ElButton>
        <ElButton v-if="waiting" :disabled="saving" @click="reject">不通过</ElButton>
        <ElButton
          type="primary"
          :loading="saving"
          :disabled="!form.phrase.trim() || !form.meaning.trim()"
          @click="save"
        >
          {{ waiting ? '通过' : '保存' }}
        </ElButton>
      </template>
    </AppWindowDialog>
  </div>
</template>
