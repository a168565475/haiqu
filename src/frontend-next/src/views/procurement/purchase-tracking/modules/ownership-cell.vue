<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseTrackingCoverage } from '@/types/purchaseTracking';
import { bomTimingText, isTaskRow } from '../tracking-display';
import type { TrackingTableRow } from '../tracking-display';

/** 归属列：任务单占满一行，它的材料缩进挂在下面。键盘聚焦材料也能看到完整属性 */
const props = defineProps<{ row: TrackingTableRow }>();
const emit = defineEmits<{ show: [cell: HTMLElement]; hide: [] }>();

const first = computed(() => (isTaskRow(props.row) ? props.row.materials[0] : props.row));
/** 采购提醒的任务单行多写订单交期和 BOM 时间；几份 BOM 时间不同时显示最早的，悬停看全部 */
const bom = computed(() => {
  if (!isTaskRow(props.row) || !('bom_created_at' in props.row.materials[0])) return null;
  const rows = props.row.materials as PurchaseTrackingCoverage[];
  const [earliest = null] = rows.flatMap(row => row.bom_created_at ?? []).sort();
  return {
    delivery: rows[0].order_delivery_date,
    created: formatDateTime(earliest),
    timing: [...new Set(rows.map(bomTimingText))].join('\n')
  };
});
</script>

<template>
  <div v-if="isTaskRow(row)" class="task-heading" data-testid="tracking-order">
    <strong class="font-600">{{ first.task_number }}</strong>
    <span>{{ first.product_name || '产品待核对' }}</span>
    <template v-if="bom">
      <span v-if="bom.delivery" class="text-secondary">订单交期：{{ bom.delivery }}</span>
      <StatusTag
        v-else
        class="is-urgent"
        tone="waiting"
        label="缺订单交期"
        title="订单交期未填写，需核对补充"
        data-testid="order-date-missing"
      />
      <span class="text-secondary" :title="bom.timing">BOM创建：{{ bom.created }}</span>
    </template>
  </div>
  <template v-else>
    <span class="branch" :class="{ 'is-last': row.isLast }" aria-hidden="true" />
    <div
      class="material-name"
      tabindex="0"
      data-testid="tracking-material"
      :aria-label="`查看材料属性：${row.material_name || '材料待核对'}`"
      @focus="emit('show', $event.currentTarget as HTMLElement)"
      @blur="emit('hide')"
      @keydown.esc="emit('hide')"
    >
      {{ row.material_name || '材料待核对' }}
    </div>
  </template>
</template>

<style scoped lang="scss">
// 表格左右滚动时，任务单号一直看得见
.task-heading {
  position: sticky;
  left: 20px;
  display: inline-flex;
  align-items: center;
  gap: 16px;
  white-space: nowrap;
}

.material-name {
  overflow: hidden;
  padding-left: 16px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

// 归属连线相对整个格子定位，和 BOM 裁剪明细、采购单的画法一致
.branch {
  position: absolute;
  top: 0;
  bottom: -1px;
  left: 20px;
  width: 10px;
  border-left: 1px solid var(--erp-color-border-strong);
  pointer-events: none;

  &::after {
    position: absolute;
    top: 50%;
    right: 0;
    left: 0;
    border-top: 1px solid var(--erp-color-border-strong);
    content: '';
  }

  &.is-last {
    bottom: 50%;

    &::after {
      top: 100%;
    }
  }
}
</style>
