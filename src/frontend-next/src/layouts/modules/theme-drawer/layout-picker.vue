<script setup lang="ts">
import type { LayoutMode } from '@/theme/settings';

const mode = defineModel<LayoutMode>({ required: true });

/** 小图：sider 是左侧各栏的宽度，header 表示一级菜单在顶部 */
const layouts: Array<{ value: LayoutMode; label: string; sider: number[]; top: boolean }> = [
  { value: 'vertical', label: '左侧菜单', sider: [18], top: false },
  { value: 'vertical-mix', label: '左侧菜单混合', sider: [8, 16], top: false },
  { value: 'horizontal', label: '顶部菜单', sider: [], top: true },
  { value: 'horizontal-mix', label: '顶部菜单混合', sider: [18], top: true }
];
</script>

<template>
  <div class="grid grid-cols-2 gap-12px" role="radiogroup" aria-label="布局模式">
    <button
      v-for="item in layouts"
      :key="item.value"
      type="button"
      role="radio"
      class="layout-card"
      :class="{ 'is-active': mode === item.value }"
      :aria-checked="mode === item.value"
      @click="mode = item.value"
    >
      <span class="layout-preview" :class="{ 'flex-col': item.top }" aria-hidden="true">
        <i v-if="item.top" class="is-strong h-12px"></i>
        <template v-else>
          <i v-for="width in item.sider" :key="width" class="is-strong" :style="{ width: `${width}px` }"></i>
        </template>
        <span class="flex flex-1 gap-5px" :class="{ 'flex-col': !item.top }">
          <i v-if="!item.top" class="h-10px"></i>
          <template v-else>
            <i v-for="width in item.sider" :key="width" :style="{ width: `${width}px` }"></i>
          </template>
          <i class="is-soft flex-1"></i>
        </span>
      </span>
      {{ item.label }}
    </button>
  </div>
</template>

<style scoped lang="scss">
.layout-card {
  display: grid;
  gap: 6px;
  justify-items: center;
  color: var(--erp-color-text-secondary);
  background: transparent;
  font-size: 13px;
}

.layout-preview {
  display: flex;
  gap: 5px;
  width: 100%;
  height: 72px;
  padding: 7px;
  border: 2px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);

  i {
    display: block;
    border-radius: 3px;
    background: var(--erp-color-brand-light-7);
  }

  .is-strong {
    background: var(--erp-color-brand);
  }

  .is-soft {
    background: var(--erp-color-selected);
  }
}

.layout-card:hover .layout-preview {
  border-color: var(--erp-color-brand-light-5);
}

.layout-card.is-active {
  color: var(--erp-color-selected-text);

  .layout-preview {
    border-color: var(--erp-color-brand);
  }
}
</style>
