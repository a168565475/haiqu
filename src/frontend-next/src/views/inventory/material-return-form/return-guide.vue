<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { returnArea, returnPhases, returnSteps } from './return-steps';
import type { ReturnForm, ReturnPicker } from './return-steps';

/** “教我退料”：点了才加载 */
const props = defineProps<{ form: ReturnForm; picker?: ReturnPicker }>();
const emit = defineEmits<{ close: [] }>();
const { loading, saving, registered } = props.form;

const paused = computed(() => loading.value || saving.value);
const steps = (guide: GuideContext) => returnSteps(props.form, props.picker, guide);
const notice = { title: '退料办好了', message: '料已经算回库存。在「登记退料」里能查到。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="returnPhases"
    :paused="paused"
    :area="returnArea"
    :finished="() => registered"
    :notice="() => notice"
    @close="emit('close')"
  />
</template>
