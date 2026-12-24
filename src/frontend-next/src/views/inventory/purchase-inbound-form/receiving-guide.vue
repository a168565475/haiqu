<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { guideState } from '@/components/guide/guide-start';
import { receivingGuide } from '../purchase-inbound-list/receiving-docs';
import type { ReceivingTarget } from '../purchase-inbound-list/receiving-docs';
import { receivingPhases, receivingSteps } from './receiving-steps';
import type { InboundForm } from './use-inbound-form';

/** “教我收货”：点了才加载 */
const props = defineProps<{ form: InboundForm; submitText: string }>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const { loading, submitting, receiptCreated, isSample } = props.form;

const paused = computed(() => loading.value || submitting.value);
const steps = (guide: GuideContext) => receivingSteps(props.form, props.submitText, guide);
const notice = () => ({
  title: '收货办好了',
  message: isSample.value ? '打样的材料已经入库。' : '已经算进库存。接下来等品质检验，在「品质检验」里能看到。'
});

function open({ row, section }: ReceivingTarget) {
  const query = section ? { material_section: section } : {};
  router.push(
    row.task_receipts
      ? { name: 'material-purchase-direct-inbound', params: { taskId: row.id }, query, state: guideState }
      : { name: 'material-purchase-inbound', params: { purchaseOrderId: row.id }, query, state: guideState }
  );
}
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="receivingPhases"
    :paused="paused"
    :finished="() => receiptCreated"
    :notice="notice"
    :docs="receivingGuide"
    @pick="open"
    @close="emit('close')"
  />
</template>
