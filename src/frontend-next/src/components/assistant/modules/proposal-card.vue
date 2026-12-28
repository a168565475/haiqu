<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type {
  AssistantPriceInput,
  AssistantProposal,
  AssistantProposalItem,
  AssistantProposalPress,
  AssistantProposalState
} from '@/types/assistant';
import { useRecordRefresh } from '../use-record-refresh';
import { useReport } from '../use-report';
import ProposalPrices from './proposal-prices.vue';

/** 确认卡：写清会改什么，本人点了才执行 */
const props = defineProps<{ proposal: AssistantProposal; turnId: string }>();
const assistant = useAssistantStore();
const router = useRouter();
const refreshRecords = useRecordRefresh();
const report = useReport();
/** 整问已经标过“答得不对”的，卡上不再给一个 */
const canReport = computed(() => !assistant.turns.find(turn => turn.id === props.turnId)?.reported);

const states: Record<AssistantProposalState, { label: string; tone: StatusTone }> = {
  PRICING: { label: '等你填单价', tone: 'waiting' },
  WAITING: { label: '等你确认', tone: 'waiting' },
  EXPIRED: { label: '已过期', tone: 'neutral' },
  DONE: { label: '已执行', tone: 'done' },
  FAILED: { label: '没有执行', tone: 'danger' },
  CANCELLED: { label: '已取消', tone: 'neutral' }
};
const isOpen = (value: AssistantProposalState) => value === 'WAITING' || value === 'PRICING';
const now = ref(Date.now());
const timer = setInterval(() => (now.value = Date.now()), 5000);
onBeforeUnmount(() => clearInterval(timer));

/** 开着页面放久了，到点就按过期显示；真正的判断在服务器 */
const state = computed<AssistantProposalState>(() => {
  const { state: saved, expires_at: end } = props.proposal;
  return isOpen(saved) && Date.parse(end) <= now.value ? 'EXPIRED' : saved;
});
const working = ref('');
/** 正在改填过的单价；没重新算完之前不能确认 */
const repricing = ref(false);
const pricing = computed(() => state.value === 'PRICING' || (state.value === 'WAITING' && repricing.value));

/** 几条的卡：逐条勾选，共同的内容只写一次 */
const batch = computed(() => props.proposal.items.length > 1);
const ready = computed(() => props.proposal.items.filter(item => item.status === 'WAITING').map(item => item.number));
const chosen = ref<number[]>([]);
watch(
  () => `${props.proposal.expires_at} ${ready.value.join()}`,
  () => (chosen.value = props.proposal.by_request ? [...ready.value] : []),
  { immediate: true }
);
function toggle(number: number) {
  chosen.value = chosen.value.includes(number) ? chosen.value.filter(one => one !== number) : [...chosen.value, number];
}
/** 几条里只办了一部分时，卡头写明办了几项 */
const headline = computed(() => {
  const done = props.proposal.items.filter(item => item.status === 'DONE').length;
  return batch.value && state.value === 'DONE' ? `已执行 ${done} 项` : states[state.value].label;
});
const allChosen = computed({
  get: () => chosen.value.length === ready.value.length,
  set: on => (chosen.value = on ? [...ready.value] : [])
});

type Change = AssistantProposalItem['changes'][number];
const same = (one: Change, other: Change) =>
  one.name === other.name && one.before === other.before && one.after === other.after;
const shared = computed(() => {
  const [first, ...rest] = props.proposal.items.filter(item => item.changes.length);
  if (!batch.value || !first) return [];
  return first.changes.filter(row => rest.every(item => item.changes.some(other => same(row, other))));
});
const ownChanges = (item: AssistantProposalItem) =>
  item.changes.filter(row => !shared.value.some(common => same(common, row)));

const results: Partial<Record<AssistantProposalItem['status'], { label: string; tone: StatusTone }>> = {
  DONE: { label: '已执行', tone: 'done' },
  FAILED: { label: '没有执行', tone: 'danger' },
  CANCELLED: { label: '没选', tone: 'neutral' }
};
/** 还没确认时，只标出办不了的 */
function resultOf(item: AssistantProposalItem) {
  if (!batch.value || state.value === 'CANCELLED' || state.value === 'EXPIRED') return undefined;
  if (isOpen(state.value)) return item.status === 'FAILED' ? { label: '办不了', tone: 'danger' as const } : undefined;
  return results[item.status];
}

/** 出错时以服务器为准：可能在别的窗口办过了，或已经过期 */
async function run(action: string, work: () => Promise<void>, failed: (text: string) => void = ElMessage.error) {
  if (working.value) return;
  working.value = action;
  try {
    await work();
  } catch (error) {
    failed(apiErrorMessage(error, { fallback: '没有成功，请再试一次。' }));
    await assistant.reloadTurn(props.turnId);
  } finally {
    working.value = '';
  }
}

/** 单价没过的原因写在卡上，不能弹一下就没了 */
const priceError = ref('');

function editPrices(on: boolean) {
  repricing.value = on;
  priceError.value = '';
}

const savePrices = (prices: AssistantPriceInput[]) =>
  run(
    'price',
    async () => {
      priceError.value = '';
      await assistant.priceProposal(props.turnId, props.proposal.id, prices);
      repricing.value = false;
    },
    text => (priceError.value = text)
  );

const press = (action: AssistantProposalPress) =>
  run(action, async () => {
    const items = action === 'confirm' && batch.value ? [...chosen.value].sort((one, other) => one - other) : undefined;
    const saved = await assistant.pressProposal(props.turnId, props.proposal.id, { action, items });
    if (action === 'confirm') {
      const done = saved.items.filter(item => item.status === 'DONE');
      refreshRecords(done.map(item => ({ ...item.record, title: item.title })));
    }
    if (action === 'undo') ElMessage.info('撤回的确认卡在下面，点“确认”才会执行。');
  });
</script>

<template>
  <section class="proposal-card" :aria-label="proposal.label">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">{{ proposal.label }}</strong>
      <StatusTag :tone="states[state].tone" :label="headline" />
      <ElButton
        v-if="canReport"
        text
        class="ml-auto"
        @click="report({ id: turnId, reported: false }, `${proposal.label} ${proposal.items[0]?.title ?? ''}`)"
      >
        备得不对
      </ElButton>
    </header>
    <ElCheckbox v-if="batch && isOpen(state)" v-model="allChosen" class="h-auto!" :disabled="Boolean(working)">
      全选（{{ ready.length }} 项）
    </ElCheckbox>
    <div v-for="item in proposal.items" :key="item.number" class="flex-col gap-4px">
      <div class="flex flex-wrap items-center gap-8px">
        <ElCheckbox
          v-if="batch && isOpen(state) && item.status === 'WAITING'"
          class="h-auto!"
          :model-value="chosen.includes(item.number)"
          :aria-label="`选 ${item.title}`"
          :disabled="Boolean(working)"
          @update:model-value="toggle(item.number)"
        />
        <ElButton v-if="item.record.path" link type="primary" class="self-start" @click="router.push(item.record.path)">
          {{ item.title }}
        </ElButton>
        <b v-else class="font-600">{{ item.title }}</b>
        <StatusTag v-if="resultOf(item)" v-bind="resultOf(item)!" />
      </div>
      <dl v-if="ownChanges(item).length" class="changes">
        <template v-for="(row, index) in ownChanges(item)" :key="index">
          <dt>{{ row.name }}</dt>
          <dd>
            <template v-if="row.before">{{ `${row.before} → ` }}</template>
            <b class="font-600">{{ row.after }}</b>
          </dd>
        </template>
      </dl>
      <p v-if="item.error" class="text-danger" role="alert">{{ item.error }}</p>
      <ProposalPrices
        v-if="item.prices"
        :prices="item.prices"
        :editing="pricing"
        :open="state === 'WAITING'"
        :saving="working === 'price'"
        :error="priceError"
        @save="savePrices"
        @edit="editPrices"
      />
    </div>
    <dl v-if="shared.length" class="changes" aria-label="每一项都一样的">
      <template v-for="(row, index) in shared" :key="index">
        <dt>{{ row.name }}</dt>
        <dd>
          <template v-if="row.before">{{ `${row.before} → ` }}</template>
          <b class="font-600">{{ row.after }}</b>
        </dd>
      </template>
    </dl>
    <template v-if="isOpen(state)">
      <p class="text-13px">{{ proposal.impact }}</p>
      <p class="text-13px" :class="proposal.final ? 'text-danger font-600' : 'text-secondary'">
        {{ proposal.change_back }}
      </p>
      <footer class="flex flex-wrap items-center gap-8px">
        <ElButton
          v-if="!pricing"
          type="primary"
          :loading="working === 'confirm'"
          :disabled="Boolean(working) || (batch && !chosen.length)"
          @click="press('confirm')"
        >
          {{ batch ? `确认（${chosen.length} 项）` : '确认' }}
        </ElButton>
        <ElButton class="ml-0!" :disabled="Boolean(working)" @click="press('cancel')">取消</ElButton>
        <span class="text-12px text-secondary">{{ formatDateTime(proposal.expires_at) }} 前有效</span>
      </footer>
    </template>
    <footer v-else class="flex flex-wrap items-center gap-8px text-13px text-secondary">
      <span v-if="state === 'DONE'">{{ formatDateTime(proposal.finished_at) }} 由你确认</span>
      <span v-if="state === 'EXPIRED'">过了 15 分钟，没有执行。</span>
      <ElButton v-if="proposal.can_undo" :loading="working === 'undo'" @click="press('undo')">撤回</ElButton>
      <ElButton
        v-if="state === 'EXPIRED' || state === 'FAILED'"
        :loading="working === 'refresh'"
        @click="press('refresh')"
      >
        重新准备
      </ElButton>
    </footer>
  </section>
</template>

<style scoped lang="scss">
.proposal-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.changes {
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
