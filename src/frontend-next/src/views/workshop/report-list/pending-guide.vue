<script setup lang="ts">
import FormGuide from '@/components/guide/form-guide.vue';
import { pendingPhases, pendingSteps } from './pending-steps';
import type { PendingDialog } from './pending-steps';

/** “教我核实打卡报工”：在真实的待提交窗口里带着做，点了才加载 */
const props = defineProps<{ dialog: PendingDialog }>();
const emit = defineEmits<{ close: [] }>();
const before = props.dialog.confirmedCount;
</script>

<template>
  <FormGuide
    :steps="guide => pendingSteps(dialog, guide)"
    :phases="pendingPhases"
    :paused="!dialog.open || dialog.loading || Boolean(dialog.confirming)"
    :finished="() => dialog.confirmedCount > before"
    :notice="() => ({ title: '核实好了', message: '这张单已经算进报工记录。左边还有别的单，照样核对、提交。' })"
    @close="emit('close')"
  />
</template>
