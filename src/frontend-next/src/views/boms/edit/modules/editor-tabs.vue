<script setup lang="ts">
import { ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { injectBomEditor } from '../use-bom-editor';

/** 「订单与产品」和七个用料分区放在同一排页签里，方向键可移动焦点；添加按钮在同一行右边 */
const editor = injectBomEditor();
const { sectionTabs, activeEditorTab, activeSectionIndex, selectEditorTab, selectSection } = editor;
const { canEdit, isCuttingSection, addCatalogLine, missingCounts, revealMissing } = editor;
const tablist = ref<HTMLElement | null>(null);

const isActive = (index: number) => activeEditorTab.value === 'materials' && activeSectionIndex.value === index;

/** 有没填完的行时，点页签直接到那一行，再点到下一行 */
function openTab(index: number) {
  selectSection(index);
  if (missingCounts.value[index]) revealMissing(index);
}

function moveFocus(event: KeyboardEvent) {
  const tabs = [...(tablist.value?.querySelectorAll<HTMLButtonElement>('[role="tab"]') ?? [])];
  const current = tabs.indexOf(event.target as HTMLButtonElement);
  const targets: Record<string, number> = {
    ArrowLeft: (current - 1 + tabs.length) % tabs.length,
    ArrowRight: (current + 1) % tabs.length,
    Home: 0,
    End: tabs.length - 1
  };
  if (!(event.key in targets)) return;
  event.preventDefault();
  tabs[targets[event.key]]?.focus();
}
</script>

<template>
  <div class="editor-tabs">
    <div ref="tablist" class="tabs" role="tablist" aria-label="BOM 编辑内容" @keydown="moveFocus">
      <button
        id="bom-product-tab"
        type="button"
        role="tab"
        aria-controls="bom-product-panel"
        :aria-selected="activeEditorTab === 'product'"
        :tabindex="activeEditorTab === 'product' ? 0 : -1"
        @click="selectEditorTab('product')"
      >
        订单与产品
      </button>
      <button
        v-for="tab in sectionTabs"
        :key="tab.label"
        type="button"
        role="tab"
        aria-controls="bom-material-panel"
        :aria-selected="isActive(tab.index)"
        :tabindex="isActive(tab.index) ? 0 : -1"
        @click="openTab(tab.index)"
      >
        {{ tab.label }}
        <span class="tab-count">{{ tab.count }}</span>
        <span v-if="missingCounts[tab.index]" class="tab-missing">还差 {{ missingCounts[tab.index] }} 处</span>
      </button>
    </div>
    <ElButton v-if="canEdit && activeEditorTab === 'materials'" type="primary" :icon="Plus" @click="addCatalogLine">
      {{ isCuttingSection ? '添加部位' : '添加材料' }}
    </ElButton>
  </div>
</template>

<style scoped lang="scss">
.editor-tabs {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 14px 0 8px;
  border-bottom: 1px solid var(--erp-color-border);

  .tabs {
    display: flex;
    min-width: 0;
    gap: 4px;
    overflow-x: auto;
  }

  .tabs > button {
    position: relative;
    display: flex;
    align-items: center;
    gap: 6px;
    flex: none;
    height: 44px;
    padding: 0 12px;
    border: 0;
    color: var(--erp-color-text-secondary);
    background: transparent;
    cursor: pointer;

    &:hover {
      color: var(--erp-color-text-primary);
    }

    &:focus-visible {
      outline: 2px solid var(--erp-color-brand);
      outline-offset: -2px;
    }

    &[aria-selected='true'] {
      color: var(--erp-color-selected-text);
      font-weight: 600;

      &::after {
        position: absolute;
        right: 12px;
        bottom: 0;
        left: 12px;
        height: 2px;
        background: var(--erp-color-brand);
        content: '';
      }
    }
  }

  .tab-missing {
    color: var(--erp-color-danger);
    font-size: 12px;
    font-weight: 400;
    font-variant-numeric: tabular-nums;
  }

  .tab-count {
    font-size: 12px;
    font-weight: 400;
    font-variant-numeric: tabular-nums;
  }
}
</style>
