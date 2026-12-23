<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { isPositivePieceCount } from '@/utils/outsourcingQuantities';
import type { ManualPayableCandidate, ManualPayableReview } from '@/types/financeOutsourcePayables';

/** 财务手录与本单逐行核对：同一笔填重合的数量和金额，不同业务分别计算 */
interface ReviewDraft {
  id: string;
  candidate: ManualPayableCandidate;
  decision: ManualPayableCandidate['decision'];
  quantity: string;
  amount: string;
}

const props = defineProps<{
  candidates: ManualPayableCandidate[];
  canEdit: boolean;
  disabled: boolean;
  unit: string;
}>();
const emit = defineEmits<{ change: [reviews: ManualPayableReview[], ready: boolean] }>();

const decisionLabels = { COVER: '同一笔', INDEPENDENT: '不同业务', '': '待核对' };
const drafts = ref<ReviewDraft[]>([]);

function initial(candidate: ManualPayableCandidate): ReviewDraft {
  const covered = candidate.decision === 'COVER';
  return {
    id: candidate.id,
    candidate,
    decision: candidate.decision,
    quantity: covered ? compactDecimal(candidate.covered_quantity, '') : '',
    amount: covered ? compactDecimal(candidate.covered_amount, '') : ''
  };
}

function changed(row: ReviewDraft) {
  if (!row.candidate.editable || !row.decision) return false;
  if (row.decision !== row.candidate.decision) return true;
  const { quantity, amount } = initial(row.candidate);
  return row.decision === 'COVER' && (row.quantity !== quantity || row.amount !== amount);
}

const reviews = computed(() =>
  drafts.value.filter(changed).map((row): ManualPayableReview => ({
    id: row.candidate.id,
    manual_etag: row.candidate.etag,
    decision: row.decision as ManualPayableReview['decision'],
    ...(row.decision === 'COVER' ? { quantity: row.quantity.trim(), amount: row.amount.trim() } : {})
  }))
);
const isReady = (review: ManualPayableReview) =>
  review.decision !== 'COVER' || (isPositivePieceCount(review.quantity || '') && Boolean(review.amount));
const editable = (row: ReviewDraft) => props.canEdit && row.candidate.editable;

watch(
  () => props.candidates,
  candidates => {
    drafts.value = candidates.map(initial);
  },
  { immediate: true }
);
watch(reviews, value => emit('change', value, value.every(isReady)), { immediate: true });
</script>

<template>
  <section v-if="drafts.length" class="flex-col gap-8px">
    <h3 class="text-14px font-600">财务手录应付核对</h3>
    <ElTable :data="drafts" row-key="id">
      <ElTableColumn label="手录凭证 / 行" min-width="144">
        <template #default="{ row }">{{ row.candidate.number }} / {{ row.candidate.line_number }}</template>
      </ElTableColumn>
      <ElTableColumn prop="candidate.item_name" label="项目" min-width="110" show-overflow-tooltip />
      <ElTableColumn label="原数量 / 金额" min-width="140">
        <template #default="{ row }">
          {{ compactDecimal(row.candidate.quantity) }} {{ row.candidate.unit }} / {{ row.candidate.amount ?? '—' }} 元
        </template>
      </ElTableColumn>
      <ElTableColumn label="是否同笔" width="136">
        <template #default="{ row }">
          <ElSelect
            v-if="editable(row)"
            v-model="row.decision"
            aria-label="手录核对结果"
            placeholder="待核对"
            :disabled="disabled"
          >
            <ElOption :label="decisionLabels.COVER" value="COVER" />
            <ElOption :label="decisionLabels.INDEPENDENT" value="INDEPENDENT" />
          </ElSelect>
          <span v-else>{{ decisionLabels[row.decision as ReviewDraft['decision']] }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="`重合数量（${unit}）`" width="136">
        <template #default="{ row }">
          <ElInput
            v-if="row.decision === 'COVER' && editable(row)"
            v-model="row.quantity"
            class="max-w-112px"
            aria-label="手录重合数量"
            inputmode="numeric"
            placeholder="正整数"
            :disabled="disabled"
          />
          <span v-else>{{ row.decision === 'COVER' ? compactDecimal(row.candidate.covered_quantity) : '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="重合金额（元）" width="136">
        <template #default="{ row }">
          <ElInput
            v-if="row.decision === 'COVER' && editable(row)"
            v-model="row.amount"
            class="max-w-112px"
            aria-label="手录重合金额"
            inputmode="decimal"
            :disabled="disabled"
          />
          <span v-else>{{ row.decision === 'COVER' ? row.candidate.covered_amount : '—' }}</span>
        </template>
      </ElTableColumn>
    </ElTable>
  </section>
</template>
