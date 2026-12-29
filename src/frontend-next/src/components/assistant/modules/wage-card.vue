<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { fetchWageScheme } from '@/api/workshopReporting';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDateTime } from '@/utils/format';
import { plainPrice } from '@/utils/wage-total';
import { formatWageMoney } from '@/utils/wageMoney';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantProposal } from '@/types/assistant';
import type { WageScheme, WageSchemeLine } from '@/types/workshopReporting';
import { useProposal } from '../use-proposal';
import { useRecordRefresh } from '../use-record-refresh';

/** 审核工价：明细由页面直接取，不经过对话；看到了才能批 */
const props = defineProps<{ proposal: AssistantProposal; turnId: string }>();
const assistant = useAssistantStore();
const router = useRouter();
const refreshRecords = useRecordRefresh();
const { state, working, run, canReport, report } = useProposal(props);

const item = computed(() => props.proposal.items[0]!);
const waiting = computed(() => state.value === 'WAITING');
const scheme = ref<WageScheme | null>(null);
const loadError = ref('');

async function load() {
  loadError.value = '';
  try {
    scheme.value = (await fetchWageScheme(item.value.record.id)).data;
  } catch (error) {
    scheme.value = null;
    loadError.value = apiErrorMessage(error, { fallback: '工价明细没有取到。' });
  }
}
/** 办完的、过期的不用再取：以后翻到这张卡，看到的可能已经是改过的价 */
watch(
  () => waiting.value && props.proposal.expires_at,
  open => open && load(),
  { immediate: true }
);

const lines = computed(() => scheme.value?.lines.filter(line => line.status === 'ACTIVE') ?? []);
const usesParts = computed(() =>
  ['METAL', 'CUTTING', 'SEWING'].includes(scheme.value?.scope_craft.plan_category ?? '')
);
const lineNote = (line: WageSchemeLine) =>
  [
    usesParts.value && (line.display_label || line.display_name),
    line.counting_mode_display,
    line.production_description,
    line.previous_price && `以前 ${plainPrice(line.previous_price)}`,
    line.note
  ]
    .filter(Boolean)
    .join(' · ');
const times = (line: WageSchemeLine) =>
  (line.times_per_product ?? 1) > 1 ? `${plainPrice(line.unit_price)} × ${line.times_per_product} 次，` : '';
const totals = computed(() => [
  { label: usesParts.value ? '各工序单件合计' : '做一件合计', value: scheme.value?.declared_total },
  { label: '整单合计', value: scheme.value?.estimated_total }
]);

const returning = ref(Boolean(props.proposal.reason));
const reason = ref(props.proposal.reason);
const problem = ref('');
const enough = computed(() => reason.value.replace(/\s/g, '').length > 1);

const decide = (decision: 'APPROVE' | 'RETURN') =>
  run(
    decision,
    async () => {
      problem.value = '';
      await assistant.decideProposal(props.turnId, props.proposal.id, {
        decision,
        comment: decision === 'RETURN' ? reason.value.trim() : '',
        revision: scheme.value!.revision
      });
      refreshRecords([{ ...item.value.record, title: item.value.title }]);
    },
    text => {
      problem.value = text;
      load();
    }
  );
const prepareAgain = () =>
  run('refresh', async () => {
    await assistant.pressProposal(props.turnId, props.proposal.id, { action: 'refresh' });
  });
</script>

<template>
  <section class="wage-card" :aria-label="`${proposal.label} ${item.title}`">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">{{ proposal.label }}</strong>
      <ElButton link type="primary" @click="router.push(item.record.path)">{{ item.title }}</ElButton>
      <StatusTag v-if="waiting" tone="waiting" label="等你审批" />
      <ElButton v-if="canReport" text class="ml-auto" @click="report">备得不对</ElButton>
    </header>
    <dl class="facts">
      <template v-for="row in item.changes" :key="row.name">
        <dt>{{ row.name }}</dt>
        <dd>{{ row.after }}</dd>
      </template>
      <template v-if="waiting && scheme?.remark">
        <dt>备注</dt>
        <dd>{{ scheme.remark }}</dd>
      </template>
    </dl>

    <template v-if="waiting">
      <p v-if="loadError" class="text-danger" role="alert">
        {{ loadError }}
        <ElButton link type="primary" @click="load">重试</ElButton>
      </p>
      <p v-else-if="!scheme" class="text-secondary" role="status">正在取工价明细</p>
      <template v-else>
        <ul aria-label="工价明细">
          <li v-for="line in lines" :key="line.id" class="line">
            <div class="min-w-0 flex-1">
              <strong class="block break-words font-500">{{ line.operation_name }}</strong>
              <span class="block break-words text-13px text-secondary">{{ lineNote(line) }}</span>
            </div>
            <div class="shrink-0 text-right">
              <strong class="block font-600">{{ formatWageMoney(line.declared_price) }}</strong>
              <span class="block text-13px text-secondary">
                {{ `${times(line)}共 ${compactDecimal(line.required_quantity)}` }}
              </span>
            </div>
          </li>
        </ul>
        <dl class="font-600">
          <div v-for="row in totals" :key="row.label" class="flex justify-between">
            <dt>{{ row.label }}</dt>
            <dd>{{ formatWageMoney(row.value) }}</dd>
          </div>
        </dl>
        <p v-if="problem" class="text-danger" role="alert">{{ problem }}</p>
        <template v-if="returning">
          <ElInput
            v-model="reason"
            type="textarea"
            :rows="2"
            maxlength="500"
            placeholder="退回原因"
            aria-label="退回原因"
          />
          <footer class="flex gap-8px">
            <ElButton :disabled="Boolean(working)" @click="returning = false">不退了</ElButton>
            <ElButton
              class="ml-0!"
              type="primary"
              :disabled="!enough || Boolean(working)"
              :loading="working === 'RETURN'"
              @click="decide('RETURN')"
            >
              退回
            </ElButton>
          </footer>
        </template>
        <footer v-else class="flex gap-8px">
          <ElButton :disabled="Boolean(working)" @click="returning = true">退回</ElButton>
          <ElButton
            class="flex-1 ml-0!"
            type="primary"
            :disabled="Boolean(working)"
            :loading="working === 'APPROVE'"
            @click="decide('APPROVE')"
          >
            批准
          </ElButton>
        </footer>
      </template>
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
.wage-card {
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

.line {
  display: flex;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
}
</style>
