<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { guideState } from '@/components/guide/guide-start';
import { outboundGuide } from '../finished-list/outbound-docs';
import { outboundArea, outboundPhases, outboundSteps } from './outbound-steps';
import type { OutboundFormState } from './use-outbound-form';

/** “教我出库”：点了才加载 */
const props = defineProps<{ form: OutboundFormState }>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const { loading, submitting, submitted } = props.form;

const paused = computed(() => loading.value || submitting.value);
const steps = (guide: GuideContext) => outboundSteps(props.form, guide);
const notice = { title: '出货单开好了', message: '库存已经扣掉。在「成品出库记录」里能看到。' };
const open = (query: LocationQueryRaw) =>
  router.push({ name: 'finished-goods-outbound-new', query, state: guideState });
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="outboundPhases"
    :paused="paused"
    :area="outboundArea"
    :finished="() => submitted"
    :notice="() => notice"
    :docs="outboundGuide"
    @pick="open"
    @close="emit('close')"
  />
</template>
