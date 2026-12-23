<script setup lang="ts">
import { computed, ref } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { compactDecimal } from '@/utils/compactDecimal';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import OutsourcingQualityDialog from '@/components/outsourcing/OutsourcingQualityDialog.vue';
import { hasAmount } from '../outsource-labels';
import { useOutsourceDetail } from '../use-outsource-detail';
import DetailFacts from './detail-facts.vue';
import ManualReview from './manual-review.vue';
import PricingForm from './pricing-form.vue';

/** 外发应付明细：核价、手录核对和财务确认在同一窗口办完 */
const props = defineProps<{ id: string }>();
const emit = defineEmits<{ close: []; updated: []; openRecord: [id: string] }>();

const state = useOutsourceDetail(props.id, () => emit('updated'));
const {
  has,
  canConfirm,
  detail,
  loading,
  saving,
  stale,
  error,
  form,
  coverage,
  reviews,
  reviewsReady,
  editing,
  mayConfirm,
  canReviewConfirmed,
  unresolved,
  hasEdits,
  canSave,
  load,
  changeReviews,
  submit
} = state;
const showQuality = ref(false);
useUnsavedChanges(() => (hasEdits.value ? [form, coverage.value, reviews.value] : null));

const blocked = computed(() => loading.value || stale.value);
const differences = computed(() => {
  const row = detail.value;
  return [
    { value: row?.paper_coverage_difference, source: '旧账凭证', target: '原凭证' },
    { value: row?.manual_coverage_difference, source: '财务手录', target: '手录明细' }
  ].filter(item => hasAmount(item.value));
});

function close() {
  if (!saving.value) emit('close');
}
</script>

<template>
  <AppWindowDialog
    model-value
    title="外发应付明细"
    :width="960"
    :min-width="280"
    :auto-max-height-ratio="0.94"
    :minimizable="false"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @update:model-value="close"
  >
    <div v-loading="loading" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton v-if="!detail || stale" link type="primary" @click="load">重新读取</ElButton>
      </ElAlert>
      <template v-if="detail">
        <DetailFacts
          :detail="detail"
          :has="has"
          @open-record="emit('openRecord', $event)"
          @open-quality="showQuality = true"
        />
        <PricingForm :detail="detail" :state="state" />
        <ManualReview
          :candidates="detail.manual_candidates"
          :unit="detail.unit"
          :can-edit="editing || canReviewConfirmed"
          :disabled="saving || stale"
          @change="changeReviews"
        />
        <ElAlert
          v-if="unresolved && detail.status === 'WAITING_FINANCE_CONFIRM'"
          type="warning"
          :closable="false"
          title="还有手录明细待核对。请逐笔选择核对结果，保存核价后再确认应付。"
        />
        <p v-if="hasAmount(detail.manual_coverage_quantity) || hasAmount(detail.manual_coverage_amount)">
          手录已覆盖 {{ compactDecimal(detail.manual_coverage_quantity) }} {{ detail.unit }}，{{
            detail.manual_coverage_amount
          }}
          元。
        </p>
        <ElAlert
          v-for="item in differences"
          :key="item.source"
          type="warning"
          :closable="false"
          :title="`${item.source}与核价的覆盖金额相差 ${item.value} 元，请核对${item.target}。`"
        />
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="close">关闭</ElButton>
      <ElButton v-if="editing" :disabled="blocked || !canSave" :loading="saving" @click="submit('price')">
        保存核价
      </ElButton>
      <ElButton
        v-if="editing && canConfirm && !unresolved"
        type="primary"
        :disabled="blocked || !canSave"
        :loading="saving"
        @click="submit('priceAndConfirm')"
      >
        保存并确认应付
      </ElButton>
      <ElButton
        v-if="canReviewConfirmed"
        type="primary"
        :disabled="blocked || !reviews.length || !reviewsReady"
        :loading="saving"
        @click="submit('manual')"
      >
        保存手录核对
      </ElButton>
      <ElButton
        v-if="mayConfirm"
        type="primary"
        :disabled="blocked || hasEdits || unresolved"
        :loading="saving"
        @click="submit('confirm')"
      >
        财务确认
      </ElButton>
    </template>
  </AppWindowDialog>
  <OutsourcingQualityDialog
    v-if="showQuality && detail"
    :id="detail.source_id"
    :edit="false"
    read-only
    @close="showQuality = false"
  />
</template>
