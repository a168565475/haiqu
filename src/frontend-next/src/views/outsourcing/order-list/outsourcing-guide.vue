<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';
import type { WarehouseAction } from './order-display';
import { outsourcingGuides } from './outsourcing-docs';
import { outsourcingPhases, outsourcingSteps } from './outsourcing-steps';
import type { OutsourcingEntry } from './outsourcing-steps';

/** 委外发料、收货的引导：点了才加载 */
const props = defineProps<{ dialog: { loading: boolean; entryState?: OutsourcingEntry }; action: WarehouseAction }>();
const emit = defineEmits<{ close: []; pick: [row: UnifiedOutsourcingOrder] }>();

const entry = computed(() => props.dialog.entryState);
const paused = computed(() => props.dialog.loading || !entry.value || entry.value.busy);
const docs = computed(() => outsourcingGuides.find(guide => guide.key === props.action));
const steps = (guide: GuideContext) => (entry.value ? outsourcingSteps(entry.value, guide) : []);
const notice = () =>
  props.action === 'dispatch'
    ? { title: '发料登记好了', message: '加工厂做好送回来时，点「教我收加工厂的货」。' }
    : { title: '收货登记好了', message: '已经算进库存。接下来等品质检验，在「品质检验」里能看到。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="outsourcingPhases"
    :paused="paused"
    :finished="() => Boolean(entry?.finished)"
    :notice="notice"
    :docs="docs"
    @pick="emit('pick', $event)"
    @close="emit('close')"
  />
</template>
