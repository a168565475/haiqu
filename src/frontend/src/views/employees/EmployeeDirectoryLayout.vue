<script setup lang="ts">
import { computed } from 'vue'
import { OfficeBuilding } from '@element-plus/icons-vue'

const props = defineProps<{ options: { id: string; label: string; depth: number; count: number }[] }>()
const selected = defineModel<string>({ required: true })
const visibleOptions = computed(() => props.options.filter(item => item.id === 'all' || item.count > 0))

function continues(index: number, level: number) {
  return visibleOptions.value.slice(index + 1).find(item => item.depth <= level)?.depth === level
}
</script>

<template>
  <div class="employee-department-layout">
    <aside class="erp-glass-list">
      <nav class="erp-list-surface erp-list-catalog-nav department-tree" aria-label="部门架构">
        <button
          v-for="(item, index) in visibleOptions"
          :key="item.id"
          type="button"
          class="department-option"
          :class="{ active: selected === item.id }"
          :style="{ '--depth': item.depth }"
          :aria-pressed="selected === item.id"
          :aria-label="item.label + '，' + item.count + ' 人'"
          :title="item.label"
          @click="selected = item.id"
        >
          <OfficeBuilding v-if="item.id === 'all'" aria-hidden="true" />
          <i
            v-for="level in item.depth" :key="level" aria-hidden="true"
            class="branch-line" :class="{ joint: level === item.depth, continued: continues(index, level) }"
            :style="{ left: `${level * 16}px` }"
          />
          <span>{{ item.label }}</span>
          <small>{{ item.count }}</small>
        </button>
      </nav>
    </aside>
    <slot />
  </div>
</template>

<style scoped>
.employee-department-layout {
  display: grid;
  grid-template-columns: clamp(158px, 14vw, 208px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 14px;
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.department-tree {
  --branch-gap: 2px;
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  padding: 12px 8px;
  gap: var(--branch-gap);
}

.department-tree button.department-option {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 10px 0 calc(10px + var(--depth) * 16px);
  color: var(--erp-color-text-primary);
  font: 13px var(--erp-font-body);
  border: none;
  background: transparent;
  box-shadow: none;
}

.branch-line {
  position: absolute;
  top: 0;
  bottom: 0;
}
.branch-line.continued::after {
  position: absolute;
  top: 0;
  bottom: calc(0px - var(--branch-gap));
  border-left: 1px solid var(--erp-table-frame-border);
  content: '';
}
.branch-line.joint.continued::after { top: 50%; }
.branch-line.joint::before {
  position: absolute;
  top: 0;
  height: 50%;
  width: 6px;
  border-bottom: 1px solid var(--erp-table-frame-border);
  border-left: 1px solid var(--erp-table-frame-border);
  content: '';
}
.department-tree button.department-option:hover { background: var(--erp-table-hover); }
.department-tree button.department-option.active {
  font-weight: 600;
  color: var(--erp-color-brand);
  background: var(--erp-table-selected);
}
.department-option svg { flex: none; width: 16px; height: 16px; }
.department-option span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.department-option small {
  margin-left: auto;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.department-option.active small { color: inherit; }
@media (max-height: 800px) {
  .department-tree { --branch-gap: 0px; padding-block: 10px; }
  .department-tree button.department-option { height: 32px; }
}
</style>
