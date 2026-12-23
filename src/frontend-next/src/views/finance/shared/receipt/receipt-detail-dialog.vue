<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { Receipt } from '@/types/financeReceipts';
import ReceiptDetail from './receipt-detail.vue';

/** 收款详情窗口；作废、删除等按钮由所在页面放进 actions */
defineProps<{ record?: Receipt; loading: boolean; error: string }>();
const emit = defineEmits<{ close: [] }>();
const visible = defineModel<boolean>({ required: true });
defineSlots<{ actions?: () => unknown }>();
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="收款详情"
    :width="1080"
    :auto-max-height-ratio="0.94"
    :min-width="280"
    :minimizable="false"
    destroy-on-close
    @close="emit('close')"
  >
    <div v-loading="loading" class="min-h-120px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ReceiptDetail v-if="record" :record="record" />
    </div>
    <template #footer>
      <ElButton @click="visible = false">关闭</ElButton>
      <slot name="actions" />
    </template>
  </AppWindowDialog>
</template>
