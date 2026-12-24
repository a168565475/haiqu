<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { guideState } from '@/components/guide/guide-start';
import { qualityGuide } from '../purchase-receipt-records/quality-docs';
import { qualityPhases, qualitySteps } from './quality-steps';
import type { QualityForm } from './quality-steps';

/** “教我质检”：点了才加载 */
const props = defineProps<{ form: QualityForm }>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const { loading, confirming, asking, confirmed, batch, returnCount } = props.form;

/** 确认框开着时也算正在提交，但那一步仍要说明 */
const paused = computed(() => loading.value || (confirming.value && !asking.value));
const steps = (guide: GuideContext) => qualitySteps(props.form, guide);
const notice = () => ({
  title: '检验办好了',
  message: returnCount.value ? '退货单已经开好，在「退货明细」里能看到。' : '这一批全部合格。'
});
const open = (receipt: string) =>
  router.push({ name: 'material-quality-confirmation', query: { receipt }, state: guideState });
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="qualityPhases"
    :paused="paused"
    :reset-key="batch?.id"
    :finished="() => confirmed"
    :notice="notice"
    :docs="qualityGuide"
    @pick="open"
    @close="emit('close')"
  />
</template>
