<script setup lang="ts">
import FormGuide from '@/components/guide/form-guide.vue';
import { removePhases, removeSteps } from './remove-steps';
import type { RemovableReceipt } from './use-receipt-removal';

/** “教我删填错的入库”：半成品、成品入库记录共用，点了才加载 */
const props = defineProps<{
  opened: RemovableReceipt[];
  asking: boolean;
  empty: boolean;
  loading: boolean;
  removedCount: number;
}>();
const emit = defineEmits<{ close: [] }>();
const before = props.removedCount;
</script>

<template>
  <FormGuide
    :steps="() => removeSteps(props, () => emit('close'))"
    :phases="removePhases"
    :paused="loading"
    :finished="() => removedCount > before"
    :notice="() => ({ title: '删掉了', message: '现在重新填一张对的：点「教我操作」里的入库。' })"
    @close="emit('close')"
  />
</template>
