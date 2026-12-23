<script setup lang="ts">
import { materialSpecificationValue } from '@/utils/materialAttributes';
import type { TrackingItem } from '../tracking-display';

/** 材料名称和规格；键盘聚焦也能看到完整属性 */
defineProps<{ row: TrackingItem }>();
const emit = defineEmits<{ show: [cell: HTMLElement]; hide: [] }>();
</script>

<template>
  <div
    tabindex="0"
    data-testid="tracking-material"
    :aria-label="`查看材料属性：${row.material_name || '材料待核对'}`"
    @focus="emit('show', $event.currentTarget as HTMLElement)"
    @blur="emit('hide')"
    @keydown.esc="emit('hide')"
  >
    <div class="ellipsis-text">{{ row.material_name || '材料待核对' }}</div>
    <div class="ellipsis-text text-secondary">{{ materialSpecificationValue(row) }}</div>
  </div>
</template>
