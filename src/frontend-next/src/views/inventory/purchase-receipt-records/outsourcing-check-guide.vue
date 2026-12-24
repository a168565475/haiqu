<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { checkPhases, outsourcingCheckSteps } from './outsourcing-check-steps';
import type { OutsourcingCheck } from './outsourcing-check-steps';
import { outsourcingQualityGuide } from './quality-docs';

/** “教我检验加工厂的货”：点了才加载 */
const props = defineProps<{ check: OutsourcingCheck }>();
const emit = defineEmits<{ close: []; pick: [id: string] }>();

const paused = computed(() => props.check.loading || props.check.saving);
const steps = (guide: GuideContext) => outsourcingCheckSteps(props.check, guide);
const notice = { title: '检验办好了', message: '合格的可以用了；坏的已经记下来，等着和加工厂结算。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="checkPhases"
    :paused="paused"
    :reset-key="check.detail?.id"
    :finished="() => check.finished"
    :notice="() => notice"
    :docs="outsourcingQualityGuide"
    @pick="emit('pick', $event)"
    @close="emit('close')"
  />
</template>
