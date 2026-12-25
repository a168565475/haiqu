<script setup lang="ts">
import { ArrowRight } from '@element-plus/icons-vue';
import type { TreeRow } from '../product-tree';

/** 归属列的一格：下级缩进挂在上级下面，连线画法和 BOM 裁剪明细的部位、裁片一样 */
defineProps<{ row: TreeRow }>();
const emit = defineEmits<{ toggle: [] }>();
</script>

<template>
  <span v-if="row.passing" class="line is-passing" aria-hidden="true"></span>
  <span
    v-if="row.level"
    class="line is-branch"
    :class="[`level-${row.level}`, { 'is-last': row.last }]"
    aria-hidden="true"
  ></span>
  <span v-if="row.open" class="line is-stem" :class="`level-${row.level + 1}`" aria-hidden="true"></span>
  <div class="node" :class="`level-${row.level}`">
    <button
      v-if="row.foldable"
      type="button"
      class="toggle"
      :class="{ 'is-open': row.open }"
      :aria-expanded="row.open"
      :title="row.open ? '收起' : '展开'"
      @click="emit('toggle')"
    >
      <ElIcon :size="12"><ArrowRight /></ElIcon>
      <span class="truncate" :title="row.label">{{ row.label }}</span>
    </button>
    <span v-else class="label" :title="row.label">{{ row.label }}</span>
    <span v-if="row.note" class="shrink-0 text-secondary">{{ row.note }}</span>
  </div>
</template>

<style scoped lang="scss">
.node {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;

  &.level-1 {
    padding-left: 28px;
  }

  &.level-2 {
    padding-left: 62px;
  }

  &.level-0 .toggle,
  &.level-1 .label,
  &.level-1 .toggle {
    font-weight: 600;
  }
}

.label {
  overflow: hidden;
  min-width: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.toggle {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  padding: 4px 0;
  color: inherit;
  background: transparent;
  cursor: pointer;

  .el-icon {
    flex: none;
    transition: transform 0.15s;
  }

  &.is-open .el-icon {
    transform: rotate(90deg);
  }

  &:hover {
    color: var(--erp-color-selected-text);
  }
}

// 连线相对整个格子定位，竖线正对上级的小箭头
.line {
  position: absolute;
  top: 0;
  bottom: -1px;
  left: 26px;
  border-left: 1px solid var(--erp-color-border-strong);
  pointer-events: none;

  &.level-2 {
    left: 54px;
  }

  &.is-branch {
    width: 16px;

    &::after {
      position: absolute;
      top: 50%;
      right: 0;
      left: 0;
      border-top: 1px solid var(--erp-color-border-strong);
      content: '';
    }
  }

  &.is-last {
    bottom: 50%;

    &::after {
      top: 100%;
    }
  }

  &.is-stem {
    top: calc(50% + 12px);
  }
}
</style>
