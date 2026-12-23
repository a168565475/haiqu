<script setup lang="ts">
import { computed } from 'vue';
import type { MaterialRequirementBlocker } from '@/types/materialIssue';

/** 当前车间里资料不全、暂不能领的材料；相同原因合并计数 */
const props = defineProps<{
  blockers: MaterialRequirementBlocker[];
  /** 本页分区的名称，例如“辅料与裁片”；只有一个分区时不传 */
  partitionNames?: string;
}>();

const onlyExcluded = computed(() => props.blockers.every(item => item.excluded_from_issue));
const reasons = computed(() => {
  const groups = new Map<string, number>();
  props.blockers.forEach(item => {
    const detail = item.detail || 'BOM 材料未关联可用的库存原料。';
    groups.set(detail, (groups.get(detail) || 0) + 1);
  });
  return Array.from(groups, ([detail, count]) => ({ detail, count }));
});
const hint = computed(() => {
  if (onlyExcluded.value) return '这些材料暂不可领，其他材料可正常申请。';
  return `请先核对下方资料提示${props.partitionNames ? `，系统按${props.partitionNames}分别校验` : ''}。`;
});
</script>

<template>
  <details class="requirement-warning">
    <summary>
      <strong class="text-danger font-600">当前车间有 {{ blockers.length }} 项材料资料需要处理</strong>
      <span>{{ hint }}</span>
      <em>查看明细</em>
    </summary>
    <ul>
      <li v-for="item in reasons" :key="item.detail">
        <span>{{ item.detail }}</span>
        <b v-if="item.count > 1">{{ item.count }} 项</b>
      </li>
    </ul>
  </details>
</template>

<style scoped lang="scss">
.requirement-warning {
  border: 1px solid var(--erp-color-danger-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-danger-soft);

  summary {
    display: flex;
    min-height: 40px;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 12px;
    padding: 6px 16px;
    cursor: pointer;
    list-style: none;

    &::-webkit-details-marker {
      display: none;
    }
  }

  em {
    margin-left: auto;
    color: var(--erp-color-danger);
    font-style: normal;
  }

  li {
    display: flex;
    justify-content: space-between;
    gap: 16px;
    padding: 8px 16px;
    border-top: 1px solid var(--erp-color-danger-border);
  }

  b {
    color: var(--erp-color-danger);
    font-weight: 500;
    white-space: nowrap;
  }
}
</style>
