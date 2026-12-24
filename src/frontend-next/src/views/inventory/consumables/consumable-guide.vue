<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { consumablePhases, consumableSteps } from './consumable-steps';
import type { ConsumableEntry } from './consumable-steps';

/** 耗材入库、出库的引导：点了才加载 */
const props = defineProps<{ entry: ConsumableEntry }>();
const emit = defineEmits<{ close: [] }>();
const { inbound, loadingOptions, saving, saved } = props.entry;

const paused = computed(() => loadingOptions.value || saving.value);
const steps = (guide: GuideContext) => consumableSteps(props.entry, guide);
const notice = () => ({
  title: inbound.value ? '耗材入库好了' : '耗材发好了',
  message: '点左边那一行，右边能看到每次收发。'
});
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="consumablePhases"
    :paused="paused"
    :finished="() => saved"
    :notice="notice"
    @close="emit('close')"
  />
</template>
