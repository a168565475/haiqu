<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { PurchaseSkipReason } from '@/types/taskOrder';
import { skipReasons } from '../task-lines';
import type { MarkTarget } from '../task-lines';

defineProps<{ target: MarkTarget; saving: boolean }>();
const emit = defineEmits<{ close: []; confirm: [reason: PurchaseSkipReason] }>();
const reason = ref<PurchaseSkipReason>('IN_STOCK');
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="target.whole ? `${target.name}都不买` : `不买：${target.name}`"
    :width="440"
    :min-width="280"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <p>
      选一个原因，{{
        target.whole ? `${target.name}这 ${target.lines.length} 样` : '这个物料'
      }}就不用再下单。之后可以撤销。
    </p>
    <ElRadioGroup v-model="reason" class="mt-8px flex-col items-start!" aria-label="不买的原因">
      <ElRadio v-for="(label, value) in skipReasons" :key="value" :value="value">{{ label }}</ElRadio>
    </ElRadioGroup>
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
        <ElButton class="ml-0!" type="primary" :loading="saving" @click="emit('confirm', reason)">确定不买</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
