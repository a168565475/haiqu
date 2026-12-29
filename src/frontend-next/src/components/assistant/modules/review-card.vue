<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessageBox } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantChoice, AssistantProposal } from '@/types/assistant';
import { useProposal } from '../use-proposal';
import { useRecordRefresh } from '../use-record-refresh';
import PunchSheet from './punch-sheet.vue';
import WageSheet from './wage-sheet.vue';

/** 看过就办的卡：上面是单据的内容，下面是按钮；内容没取到就没有按钮 */
const props = defineProps<{ proposal: AssistantProposal; turnId: string }>();
const assistant = useAssistantStore();
const router = useRouter();
const refreshRecords = useRecordRefresh();
const { state, working, run } = useProposal(props);

const item = computed(() => props.proposal.items[0]!);
const waiting = computed(() => state.value === 'WAITING');
const sheet = ref<InstanceType<typeof WageSheet | typeof PunchSheet>>();
/** 他看到的是哪一版 */
const seen = ref('');
const loadError = ref('');
/** 卡上正在改数量的那一条，没改完不能提交 */
const editing = ref('');

async function load() {
  seen.value = '';
  loadError.value = '';
  try {
    await nextTick();
    seen.value = await sheet.value!.load();
  } catch (error) {
    loadError.value = apiErrorMessage(error, {
      fallback: error instanceof Error && /[\u4E00-\u9FFF]/.test(error.message) ? error.message : '明细没有取到。'
    });
  }
}
/** 办完的、过期的不用再取：以后翻到这张卡，看到的可能已经改过了 */
watch(
  () => waiting.value && props.proposal.expires_at,
  open => open && load(),
  { immediate: true }
);

/** 要写原因的那个按钮，点了先出输入框 */
const explaining = ref<AssistantChoice | undefined>(
  props.proposal.reason ? props.proposal.choices.find(choice => choice.reason) : undefined
);
const reason = ref(props.proposal.reason);
const enough = computed(() => reason.value.replace(/\s/g, '').length > 1);
const problem = ref('');

const needsFinish = (error: unknown) =>
  Boolean(
    (error as { response?: { data?: { error?: { field_errors?: Record<string, unknown> } } } }).response?.data?.error
      ?.field_errors?.confirm_plan_completion
  );

const send = (choice: AssistantChoice, finish = false) =>
  assistant.decideProposal(props.turnId, props.proposal.id, {
    decision: choice.key,
    comment: choice.reason ? reason.value.trim() : '',
    seen: seen.value,
    finish
  });

/** 报完这一次整个计划就做完了的，和页面上一样再问一句 */
async function sendAndFinish(choice: AssistantChoice) {
  try {
    await send(choice);
  } catch (error) {
    if (!needsFinish(error)) throw error;
    const agreed = await ElMessageBox.confirm('报完这一次，这个计划的工序就都做完了。一起完工吗？', '完成生产计划', {
      confirmButtonText: '完工并提交',
      cancelButtonText: '先不交'
    }).catch(() => false);
    if (!agreed) return false;
    await send(choice, true);
  }
  return true;
}

const decide = (choice: AssistantChoice) =>
  run(
    choice.key,
    async () => {
      problem.value = '';
      if (await sendAndFinish(choice)) refreshRecords([{ ...item.value.record, title: item.value.title }]);
    },
    text => {
      problem.value = text;
      load();
    }
  );
const press = (choice: AssistantChoice) => {
  if (choice.reason) explaining.value = choice;
  else decide(choice);
};
const prepareAgain = () =>
  run('refresh', async () => {
    await assistant.pressProposal(props.turnId, props.proposal.id, { action: 'refresh' });
  });
</script>

<template>
  <section class="review-card" :aria-label="`${proposal.label} ${item.title}`">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">{{ proposal.label }}</strong>
      <ElButton link type="primary" @click="router.push(item.record.path)">{{ item.title }}</ElButton>
      <StatusTag v-if="waiting" tone="waiting" label="等你看过" />
    </header>
    <dl class="facts">
      <template v-for="row in item.changes" :key="row.name">
        <dt>{{ row.name }}</dt>
        <dd>{{ row.after }}</dd>
      </template>
    </dl>

    <template v-if="waiting">
      <PunchSheet
        v-if="item.record.type === 'PUNCH_REPORT'"
        ref="sheet"
        v-model:editing="editing"
        :record="item.record"
        @changed="load"
      />
      <WageSheet v-else ref="sheet" :record="item.record" />
      <p v-if="loadError" class="text-danger" role="alert">
        {{ loadError }}
        <ElButton link type="primary" @click="load">重试</ElButton>
      </p>
      <p v-else-if="!seen" class="text-secondary" role="status">正在取明细</p>
      <p v-if="problem" class="text-danger" role="alert">{{ problem }}</p>
      <template v-if="seen && explaining">
        <ElInput
          v-model="reason"
          type="textarea"
          :rows="2"
          maxlength="500"
          :placeholder="`${explaining.label}原因`"
          :aria-label="`${explaining.label}原因`"
        />
        <footer class="flex gap-8px">
          <ElButton :disabled="Boolean(working)" @click="explaining = undefined">先不{{ explaining.label }}</ElButton>
          <ElButton
            class="ml-0!"
            type="primary"
            :disabled="!enough || Boolean(working)"
            :loading="working === explaining.key"
            @click="decide(explaining)"
          >
            {{ explaining.label }}
          </ElButton>
        </footer>
      </template>
      <footer v-else-if="seen" class="flex gap-8px">
        <ElButton
          v-for="choice in proposal.choices"
          :key="choice.key"
          class="ml-0!"
          :class="{ 'flex-1': !choice.reason }"
          :type="choice.reason ? undefined : 'primary'"
          :disabled="Boolean(working) || Boolean(editing)"
          :loading="working === choice.key"
          @click="press(choice)"
        >
          {{ choice.label }}
        </ElButton>
      </footer>
    </template>
    <p v-else-if="state === 'DONE'">
      <strong class="font-600">{{ proposal.outcome }}</strong>
      <span class="ml-8px text-12px text-secondary">{{ formatDateTime(proposal.finished_at) }}</span>
    </p>
    <p v-else class="flex-y-center gap-8px text-13px text-secondary">
      {{ state === 'EXPIRED' ? '放了 15 分钟没有办。' : '没有办。' }}
      <ElButton v-if="state === 'EXPIRED'" :loading="working === 'refresh'" @click="prepareAgain">重新打开</ElButton>
    </p>
  </section>
</template>

<style scoped lang="scss">
.review-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.facts {
  display: grid;
  gap: 4px 12px;
  margin: 0;
  grid-template-columns: max-content 1fr;

  dt {
    color: var(--erp-color-text-secondary);
  }

  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
}
</style>
