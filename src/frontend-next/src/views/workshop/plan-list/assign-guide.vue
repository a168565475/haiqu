<script setup lang="ts">
import FormGuide from '@/components/guide/form-guide.vue';
import { assignPhases, assignSteps } from './assign-steps';
import type { AssignDialog } from './assign-steps';

/** “教我派工”：在真实的派工窗口里带着做，点了才加载 */
defineProps<{ dialog: AssignDialog }>();
const emit = defineEmits<{ close: [] }>();
</script>

<template>
  <FormGuide
    :steps="guide => assignSteps(dialog, guide)"
    :phases="assignPhases"
    :paused="dialog.loading || dialog.loadingOperations || dialog.saving"
    :reset-key="dialog.editing.map(person => person.id).join()"
    :finished="() => dialog.savedCount > 0"
    :notice="() => ({ title: '派好了', message: '员工打卡时会看到自己的活。以后要换人，也是点这里调整。' })"
    @close="emit('close')"
  />
</template>
