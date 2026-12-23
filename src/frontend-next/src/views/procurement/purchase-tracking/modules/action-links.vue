<script setup lang="ts">
import type { PurchaseTrackingAction } from '@/types/purchaseTracking';

defineProps<{ groups: PurchaseTrackingAction[][]; blockedReason: string }>();
const emit = defineEmits<{ open: [action: PurchaseTrackingAction] }>();
</script>

<template>
  <div class="flex flex-wrap gap-x-8px">
    <template v-for="choices in groups" :key="choices[0].kind">
      <ElButton v-if="choices.length === 1" link type="primary" @click="emit('open', choices[0])">
        {{ choices[0].label }}
      </ElButton>
      <ElDropdown v-else trigger="click" @command="emit('open', $event)">
        <ElButton link type="primary">{{ choices[0].label }}（{{ choices.length }}）</ElButton>
        <template #dropdown>
          <ElDropdownMenu>
            <ElDropdownItem v-for="action in choices" :key="action.path" :command="action">
              {{ action.source_label || action.label }}
            </ElDropdownItem>
          </ElDropdownMenu>
        </template>
      </ElDropdown>
    </template>
    <span v-if="!groups.length" class="text-secondary" :title="blockedReason || undefined">
      {{ blockedReason ? '受限' : '—' }}
    </span>
  </div>
</template>
