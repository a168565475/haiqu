<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { transferArea, transferPhases, transferSteps } from './transfer-steps';
import type { TransferForm } from './use-transfer-form';

/** “教我收发材料”：点了才加载 */
const props = defineProps<{ form: TransferForm }>();
const emit = defineEmits<{ close: [] }>();
const { loading, submitting, saved, direction, sectionFilter } = props.form;

const paused = computed(() => loading.value || submitting.value);
/** 改过选项就算答过，不用再点“就是这个” */
const answered = ref<string[]>([]);
watch(direction, () => answered.value.push('direction'));
watch(sectionFilter, () => answered.value.push('direction', 'section'));
const steps = (guide: GuideContext) =>
  transferSteps(props.form, { ...guide, settled: new Set([...guide.settled, ...answered.value]) });
const notice = { title: '保存好了', message: '库存已经变了。在「材料入库记录」「材料出库记录」里能查到。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="transferPhases"
    :paused="paused"
    :area="transferArea"
    :finished="() => saved"
    :notice="() => notice"
    @close="emit('close')"
  />
</template>
