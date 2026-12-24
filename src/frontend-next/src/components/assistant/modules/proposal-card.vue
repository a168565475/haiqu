<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { AssistantPriceInput, AssistantProposal, AssistantProposalState } from '@/types/assistant';
import { useRecordRefresh } from '../use-record-refresh';
import ProposalPrices from './proposal-prices.vue';

/** 确认卡：写清会改什么，本人点了才执行 */
const props = defineProps<{ proposal: AssistantProposal; turnId: string }>();
const assistant = useAssistantStore();
const router = useRouter();
const refreshRecords = useRecordRefresh();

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

const press = (action: 'confirm' | 'cancel' | 'refresh' | 'undo') =>
  run(action, async () => {
    const saved = await assistant.pressProposal(props.turnId, props.proposal.id, action);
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
      <StatusTag :tone="states[state].tone" :label="states[state].label" />
    </header>
    <div v-for="item in proposal.items" :key="item.number" class="flex-col gap-4px">
      <ElButton v-if="item.record.path" link type="primary" class="self-start" @click="router.push(item.record.path)">
        {{ item.title }}
      </ElButton>
      <b v-else class="font-600">{{ item.title }}</b>
      <dl class="changes">
        <template v-for="(row, index) in item.changes" :key="index">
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
          :disabled="Boolean(working)"
          @click="press('confirm')"
        >
          确认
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
