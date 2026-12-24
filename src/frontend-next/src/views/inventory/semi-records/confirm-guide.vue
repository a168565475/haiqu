<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { semiConfirmGuide } from './confirm-docs';
import { confirmPhases, confirmSteps } from './confirm-steps';
import type { RecordDetail } from './confirm-steps';

/** “教我确认入库”（半成品）：点了才加载 */
const props = defineProps<{ record: RecordDetail }>();
const emit = defineEmits<{ close: []; pick: [row: SemiReceiptRecord] }>();
const { detail, detailLoading, confirming, deleting, confirmed } = props.record;

const paused = computed(() => detailLoading.value || Boolean(confirming.value || deleting.value));
const steps = (guide: GuideContext) => confirmSteps(props.record, guide);
const notice = { title: '入库办好了', message: '已经算进半成品库存。在「材料汇总」里能查到。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="confirmPhases"
    :paused="paused"
    :reset-key="detail?.id"
    :finished="() => confirmed"
    :notice="() => notice"
    :docs="semiConfirmGuide"
    @pick="emit('pick', $event)"
    @close="emit('close')"
  />
</template>
