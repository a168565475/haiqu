<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  deleteFile,
  downloadFile,
  fetchFiles,
  fetchMine,
  fetchSchedules,
  fetchWatches,
  forget,
  proposeAlias,
  proposeHabit
} from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage, downloadErrorMessage } from '@/utils/api-error';
import { formatDate, formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import PagePanel from '@/components/page/page-panel.vue';
import { fileSize } from '@/components/assistant/file-rules';
import { endingSoon, watchTones } from '@/components/assistant/watch-rules';
import type {
  AssistantAliasStatus,
  AssistantFile,
  AssistantHabit,
  AssistantMine,
  AssistantOwnAlias,
  AssistantRemembered,
  AssistantRoleNoteKind,
  AssistantRoleNoteStatus,
  AssistantRoleRule,
  AssistantSchedule,
  AssistantWatch
} from '@/types/assistant';

const tones: Record<AssistantAliasStatus, StatusTone> = {
  PRIVATE: 'neutral',
  PROPOSED: 'waiting',
  APPROVED: 'done',
  REJECTED: 'neutral'
};
const roleTexts: Record<AssistantRoleNoteStatus, string> = {
  PROPOSED: '已提议给本岗位，待审核',
  APPROVED: '本岗位已在用',
  REJECTED: '提议没有通过',
  DISABLED: '管理员已停用'
};
const ruleKinds: Record<AssistantRoleNoteKind, string> = { NOTE: '说明', ALIAS: '叫法', WAY: '常见做法' };
const assistant = useAssistantStore();
const route = useRoute();
const router = useRouter();
/** 通知里没有对话（对话删了）时后端给的编号 */
const NO_CONVERSATION = '00000000-0000-0000-0000-000000000000';
/** 从通知点进来：打开那个对话，地址里不留编号 */
watch(
  () => route.query.conversation,
  id => {
    if (typeof id !== 'string' || !id) return;
    if (id !== NO_CONVERSATION) {
      assistant.opened = true;
      assistant.openConversation(id);
    }
    router.replace({ name: 'assistant-mine' });
  },
  { immediate: true }
);
const mine = ref<AssistantMine | null>(null);
const files = ref<AssistantFile[]>([]);
const watches = ref<AssistantWatch[]>([]);
const schedules = ref<AssistantSchedule[]>([]);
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
    [mine.value, files.value, watches.value, schedules.value] = await Promise.all([
      fetchMine(),
      fetchFiles(),
      fetchWatches(),
      fetchSchedules()
    ]);
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '加载失败。' });
  } finally {
    loading.value = false;
  }
}

/** 确认后删一条，删完重新取 */
async function confirmAndDelete(id: string, message: string, action: () => Promise<void>) {
  try {
    await ElMessageBox.confirm(message, '删除', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    });
  } catch {
    return;
  }
  working.value = id;
  try {
    await action();
    await load();
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有删除成功，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

function remove(kind: AssistantRemembered['kind'], id: string, text: string) {
  return confirmAndDelete(id, `删除“${text}”？以后的对话里就不认得了。`, () => forget(kind, id));
}

function removeFile(file: AssistantFile) {
  return confirmAndDelete(file.id, `删除“${file.name}”？删除后找不回来。`, () => deleteFile(file.id));
}

async function download(file: AssistantFile) {
  working.value = file.id;
  try {
    await downloadFile(file);
  } catch (reason) {
    ElMessage.error(await downloadErrorMessage(reason, { fallback: '没有下载成功，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

/** 改好后 memoryChanges 会变，下面跟着重新取 */
async function act(id: string, action: () => Promise<void>) {
  working.value = id;
  try {
    await action();
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有办成，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

/** 有岗位、开放了岗位知识才能提议 */
const canPropose = computed(() => Boolean(mine.value?.role_notes_enabled && mine.value.roles.length));
const roleNames = computed(() => mine.value?.roles.map(role => role.name).join('、') ?? '');
/** 提议过又被管理员处理了的，不再给按钮 */
const roleAction = (status: AssistantRoleNoteStatus | '') => {
  if (!canPropose.value || status === 'APPROVED' || status === 'DISABLED') return '';
  return status === 'PROPOSED' ? '撤回岗位提议' : '提议给本岗位';
};

async function propose(id: string, action: () => Promise<unknown>, done: string) {
  working.value = id;
  try {
    await action();
    mine.value = await fetchMine();
    ElMessage.success(done);
  } catch (reason) {
    ElMessage.error(apiErrorMessage(reason, { fallback: '没有提交成功，请再试一次。' }));
  } finally {
    working.value = '';
  }
}

function proposeToFactory(alias: AssistantOwnAlias) {
  const on = alias.status !== 'PROPOSED';
  return propose(alias.id, () => proposeAlias(alias.id, on), on ? '已提交，管理员通过后全厂可用' : '已撤回');
}

function proposeToRole(row: AssistantOwnAlias | AssistantHabit) {
  const on = row.role_status !== 'PROPOSED';
  return propose(
    row.id,
    () => ('phrase' in row ? proposeAlias(row.id, on, true) : proposeHabit(row.id, on)),
    on ? '已提交，管理员通过后本岗位都能用' : '已撤回'
  );
}

onMounted(load);
// 旁边的对话栏里新记了、撤销了，这里跟着更新
watch(() => assistant.memoryChanges, load);
</script>

<template>
  <section v-loading="loading" class="flex-col gap-14px" aria-label="我的智能体">
    <div class="flex-y-center gap-8px">
      <h1 class="text-20px font-600 leading-28px">我的智能体</h1>
      <span v-if="count" class="text-secondary">记住了 {{ count }}</span>
    </div>
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <template v-else-if="mine">
      <PagePanel
        v-if="mine.role_notes_enabled"
        title="本岗位的约定"
        :note="roleNames ? `${roleNames}，智能体按这些来查、来答` : '你还没有分配岗位'"
        flush
      >
        <ElTable :data="mine.role_notes" row-key="id" empty-text="还没有">
          <ElTableColumn label="约定" min-width="360">
            <template #default="{ row }">
              <span class="[overflow-wrap:anywhere]">{{ row.phrase ? `${row.phrase} = ${row.text}` : row.text }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="类型" width="120">
            <template #default="{ row }">{{ ruleKinds[(row as AssistantRoleRule).kind] }}</template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="盯着的事" note="等到了在 ERP 里通知你一次" flush>
        <ElTable :data="watches" row-key="id" empty-text="还没有。在对话里说“某张单的料到了告诉我”，它就会替你盯着">
          <ElTableColumn prop="what" label="盯什么" min-width="240" show-overflow-tooltip />
          <ElTableColumn label="结果" min-width="300" show-overflow-tooltip>
            <template #default="{ row }">{{ row.result || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="状态" width="130">
            <template #default="{ row }">
              <StatusTag :tone="watchTones[(row as AssistantWatch).status]" :label="row.status_label" />
            </template>
          </ElTableColumn>
          <ElTableColumn label="盯到" width="140">
            <template #default="{ row }">{{ row.active ? formatDate(row.expires_at) : '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <template v-if="row.active">
                <ElButton
                  v-if="endingSoon(row as AssistantWatch)"
                  link
                  type="primary"
                  :disabled="working === row.id"
                  @click="act(row.id, () => assistant.changeWatch(row.id, 'renew'))"
                >
                  再盯 30 天
                </ElButton>
                <ElButton
                  link
                  type="primary"
                  :disabled="working === row.id"
                  @click="act(row.id, () => assistant.changeWatch(row.id, 'stop'))"
                >
                  不盯了
                </ElButton>
              </template>
              <template v-else>—</template>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="定时报" note="到点在 ERP 里通知你，要改时间在对话里说" flush>
        <ElTable :data="schedules" row-key="id" empty-text="还没有。在对话里说“每天早上八点给我一份简报”，它就会按时报">
          <ElTableColumn prop="label" label="报什么" min-width="200" />
          <ElTableColumn prop="when" label="什么时候" min-width="200" show-overflow-tooltip />
          <ElTableColumn label="下一次" min-width="200">
            <template #default="{ row }">{{ row.active ? formatDateTime(row.next_at) : row.stopped_why }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <ElButton
                v-if="row.active"
                link
                type="primary"
                :disabled="working === row.id"
                @click="act(row.id, () => assistant.stopSchedule(row.id))"
              >
                不报了
              </ElButton>
              <template v-else>—</template>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="叫法" flush>
        <ElTable :data="mine.aliases" row-key="id" empty-text="还没有。在对话里说“大黑管就是黑色圆管”，它就会记下来">
          <ElTableColumn prop="phrase" label="叫法" min-width="140" show-overflow-tooltip />
          <ElTableColumn prop="meaning" label="ERP 里的名称" min-width="200" show-overflow-tooltip />
          <ElTableColumn label="谁能用" width="220">
            <template #default="{ row }">
              <StatusTag :tone="tones[row.status as AssistantAliasStatus]" :label="row.status_label" />
              <p v-if="row.role_status" class="text-12px text-secondary">
                {{ roleTexts[row.role_status as AssistantRoleNoteStatus] }}
              </p>
            </template>
          </ElTableColumn>
          <ElTableColumn label="最近用到" width="190">
            <template #default="{ row }">{{ row.last_used_at ? formatDateTime(row.last_used_at) : '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="300" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status !== 'APPROVED'">
                <ElButton
                  link
                  type="primary"
                  :disabled="working === row.id"
                  @click="proposeToFactory(row as AssistantOwnAlias)"
                >
                  {{ row.status === 'PROPOSED' ? '撤回提议' : '提议全厂用' }}
                </ElButton>
                <ElButton
                  v-if="roleAction(row.role_status)"
                  link
                  type="primary"
                  :disabled="working === row.id"
                  @click="proposeToRole(row as AssistantOwnAlias)"
                >
                  {{ roleAction(row.role_status) }}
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
          <ElTableColumn label="你说的话" min-width="360">
            <template #default="{ row }">
              <span class="[overflow-wrap:anywhere]">{{ row.text }}</span>
              <p v-if="row.role_status" class="text-12px text-secondary">
                {{ roleTexts[row.role_status as AssistantRoleNoteStatus] }}
              </p>
            </template>
          </ElTableColumn>
          <ElTableColumn label="记下时间" width="190">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="200">
            <template #default="{ row }">
              <ElButton
                v-if="roleAction(row.role_status)"
                link
                type="primary"
                :disabled="working === row.id"
                @click="proposeToRole(row as AssistantHabit)"
              >
                {{ roleAction(row.role_status) }}
              </ElButton>
              <ElButton link type="danger" :disabled="working === row.id" @click="remove('HABIT', row.id, row.text)">
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="文件" note="只有你能看，30 天后自动删除" flush>
        <ElTable :data="files" row-key="id" empty-text="还没有文件">
          <ElTableColumn prop="name" label="名称" min-width="260" show-overflow-tooltip />
          <ElTableColumn label="来源" width="100">
            <template #default="{ row }">{{ row.kind === 'EXPORT' ? '导出' : '上传' }}</template>
          </ElTableColumn>
          <ElTableColumn label="大小" width="110">
            <template #default="{ row }">{{ fileSize(row.size_bytes ?? 0) }}</template>
          </ElTableColumn>
          <ElTableColumn label="时间" width="190">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <ElButton link type="primary" :disabled="working === row.id" @click="download(row as AssistantFile)">
                下载
              </ElButton>
              <ElButton link type="danger" :disabled="working === row.id" @click="removeFile(row as AssistantFile)">
                删除
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
    </template>
  </section>
</template>
