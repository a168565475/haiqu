<script setup lang="ts">
import FormGuide from '@/components/guide/form-guide.vue';
import type { WorkReport } from '@/types/workshopReporting';
import { fixPhases, fixSteps } from './fix-steps';

/** “教我改报工”“教我删报工”：在报工记录页上带着做，点了才加载 */
const props = defineProps<{
  mode: 'edit' | 'delete';
  report: WorkReport | null;
  loading: boolean;
  canEdit: boolean;
  deleting: boolean;
  reason: string;
  busy: boolean;
  deletedCount: number;
}>();
const emit = defineEmits<{ close: [] }>();
const before = props.deletedCount;
</script>

<template>
  <FormGuide
    :steps="guide => fixSteps(props, guide)"
    :phases="fixPhases[mode]"
    :paused="loading || busy"
    :finished="() => deletedCount > before"
    :notice="() => ({ title: '删掉了', message: '数量和工钱已经重新算过。要重新报的，点「新增报工」。' })"
    @close="emit('close')"
  />
</template>
