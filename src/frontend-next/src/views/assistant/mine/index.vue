<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchMine, forget, proposeAlias } from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantAlias, AssistantAliasStatus, AssistantMine, AssistantRemembered } from '@/types/assistant';

const tones: Record<AssistantAliasStatus, StatusTone> = {
  PRIVATE: 'neutral',
  PROPOSED: 'waiting',
  APPROVED: 'done',
  REJECTED: 'neutral'
};
const assistant = useAssistantStore();
const mine = ref<AssistantMine | null>(null);
const loading = ref(false);
const working = ref('');
const error = ref('');
const count = computed(() => {
  if (!mine.value) return '';
  const own = mine.value.aliases.filter(alias => alias.status !== 'APPROVED').length;
  return `${mine.value.habits.length + own} / ${mine.value.limit} 条`;
});

async function load() {
  loading.value = true;
  error.value = '';
  try {
    mine.value = await fetchMine();
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '加载失败。' });
  } finally {
    loading.value = false;
  }
}

async function remove(kind: AssistantRemembered['kind'], id: string, text: string) {
  try {
    await ElMessageBox.confirm(`删除“${text}”？以后的对话里就不认得了。`, '删除', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    });
  } catch {
    return;
  }
  working.value = id;
  try {
    await forget(kind, id);
    await load();
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有删除成功，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

async function propose(alias: AssistantAlias, proposed: boolean) {
  working.value = alias.id;
  try {
    const saved = await proposeAlias(alias.id, proposed);
    if (mine.value) mine.value.aliases = mine.value.aliases.map(row => (row.id === saved.id ? saved : row));
    ElMessage.success(proposed ? '已提交，管理员通过后全厂可用' : '已撤回');
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有提交成功，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

onMounted(load);
// 旁边的对话栏里新记了、撤销了，这里跟着更新
watch(() => assistant.memoryChanges, load);
</script>

<template>
  <section v-loading="loading" class="flex-col gap-14px" aria-label="我的智能体">
    <div class="flex-y-center gap-8px">
      <h1 class="text-20px font-600 leading-28px">记住了什么</h1>
      <span class="text-secondary">{{ count }}</span>
    </div>
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <template v-else-if="mine">
      <PagePanel title="叫法" flush>
        <ElTable :data="mine.aliases" row-key="id" empty-text="还没有。在对话里说“大黑管就是黑色圆管”，它就会记下来">
          <ElTableColumn prop="phrase" label="叫法" min-width="140" show-overflow-tooltip />
          <ElTableColumn prop="meaning" label="ERP 里的名称" min-width="200" show-overflow-tooltip />
          <ElTableColumn label="谁能用" width="220">
            <template #default="{ row }">
              <StatusTag :tone="tones[row.status as AssistantAliasStatus]" :label="row.status_label" />
            </template>
          </ElTableColumn>
          <ElTableColumn label="最近用到" width="190">
            <template #default="{ row }">{{ row.last_used_at ? formatDateTime(row.last_used_at) : '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status !== 'APPROVED'">
                <ElButton
                  link
                  type="primary"
                  :disabled="working === row.id"
                  @click="propose(row as AssistantAlias, row.status !== 'PROPOSED')"
                >
                  {{ row.status === 'PROPOSED' ? '撤回提议' : '提议全厂用' }}
                </ElButton>
                <ElButton
                  link
                  type="danger"
                  :disabled="working === row.id"
                  @click="remove('ALIAS', row.id, `${row.phrase} = ${row.meaning}`)"
                >
                  删除
                </ElButton>
              </template>
              <template v-else>—</template>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="习惯" flush>
        <ElTable :data="mine.habits" row-key="id" empty-text="还没有。在对话里说“记住，我只看金工车间”，它就会记下来">
          <ElTableColumn prop="text" label="你说的话" min-width="360" show-overflow-tooltip />
          <ElTableColumn label="记下时间" width="190">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="110">
            <template #default="{ row }">
              <ElButton link type="danger" :disabled="working === row.id" @click="remove('HABIT', row.id, row.text)">
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
    </template>
  </section>
</template>
