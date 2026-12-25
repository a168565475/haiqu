<script setup lang="ts">
import PurchasePlanBatchDetails from '@/components/procurement/PurchasePlanBatchDetails.vue';
import type { PurchasePlanDetail } from '@/types/purchasePlans';
import { formatAmount } from '../plan-display';

/** 展开行：来源 BOM、备注和下单记录 */
defineProps<{ detail: PurchasePlanDetail | null; error: string }>();
const emit = defineEmits<{ retry: [] }>();
</script>

<template>
  <div class="px-16px py-8px">
    <template v-if="detail">
      <div class="flex flex-wrap gap-x-24px gap-y-4px pb-8px font-600 empty:hidden">
        <template v-if="detail.source_versions.length > 1">
          <span v-for="(source, index) in detail.source_versions" :key="index">
            {{ [source.bom_number, source.color, source.name].filter(Boolean).join(' · ') }}
            <template v-if="source.required">需购 {{ formatAmount(source.required) }}</template>
          </span>
        </template>
        <span v-else-if="!detail.batches.length">{{ detail.bom_number }}</span>
        <span v-if="detail.note">{{ detail.note }}</span>
      </div>
      <PurchasePlanBatchDetails :batches="detail.batches" :purchase-reminders="detail.purchase_reminders" />
    </template>
    <ElAlert v-else-if="error" :title="error" type="error" :closable="false">
      <ElButton link @click="emit('retry')">重试</ElButton>
    </ElAlert>
    <p v-else class="text-secondary" role="status">正在读取下单记录</p>
  </div>
</template>
