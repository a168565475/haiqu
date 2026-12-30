<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { PurchaseProblemReason } from '@/types/taskOrder';
import { problemReasons } from '../task-lines';
import type { MarkTarget } from '../task-lines';

defineProps<{ target: MarkTarget; saving: boolean }>();
const emit = defineEmits<{ close: []; confirm: [reason: PurchaseProblemReason, note: string] }>();
const reason = ref<PurchaseProblemReason>('QUANTITY');
const note = ref('');
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="target.whole ? `${target.name}都有问题` : `有问题：${target.name}`"
    :width="440"
    :min-width="280"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <p>
      选一个原因，做 BOM 的人会看到。{{
        target.whole ? `${target.name}这 ${target.lines.length} 样` : '这个物料'
      }}先不下单，BOM 改好后自动回来。
    </p>
    <ElRadioGroup v-model="reason" class="mt-8px flex-col items-start!" aria-label="有什么问题">
      <ElRadio v-for="(label, value) in problemReasons" :key="value" :value="value">{{ label }}</ElRadio>
    </ElRadioGroup>
    <ElInput v-model="note" class="mt-8px" maxlength="200" aria-label="说明" placeholder="补充一句，可以不写" />
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
        <ElButton class="ml-0!" type="primary" :loading="saving" @click="emit('confirm', reason, note.trim())">
          确定
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
