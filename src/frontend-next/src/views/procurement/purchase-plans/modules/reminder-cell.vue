<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import DeliveryStatusTag from '@/components/common/DeliveryStatusTag.vue';
import type { DeliveryReminder } from '@/types/deliveryReminders';

/** 交期状态，下面是跟进截止日和欠量；与其他任务共用的批次不给单独的截止日 */
defineProps<{ reminder: DeliveryReminder | null }>();
</script>

<template>
  <DeliveryStatusTag :reminder="reminder" />
  <template v-if="reminder && !reminder.shared">
    <div v-if="reminder.due" class="mt-2px text-12px">截止 {{ reminder.due }}</div>
    <div v-if="reminder.quantity !== null" class="text-12px text-secondary">
      欠 {{ compactDecimal(reminder.quantity) }} {{ reminder.unit }}
    </div>
  </template>
</template>
