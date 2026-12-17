<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Check } from '@element-plus/icons-vue'

const props = defineProps<{
  title: string
  summary: string
  groups: { parent: string; choices: { key: string; label: string; checked: boolean; partial?: boolean; bomCount?: number }[] }[]
  productCount?: number
  autoFocus: boolean
}>()
const emit = defineEmits<{ toggle: [key: string, checked: boolean]; cancel: []; confirm: [] }>()
const panel = ref<HTMLElement>()
onMounted(() => {
  if (props.autoFocus) panel.value?.focus({ preventScroll: true })
})
</script>

<template>
  <div class="print-piece-mask">
    <section ref="panel" class="print-piece-picker" role="dialog" :aria-label="title" tabindex="-1" @keydown.esc.stop="emit('cancel')">
      <header><h3>{{ title }}</h3><span class="muted">{{ summary }}</span></header>
      <div class="print-piece-list">
        <div class="print-piece-columns" aria-hidden="true"><span>部位</span><span>裁片</span></div>
        <div v-for="part in groups" :key="part.parent" class="print-piece-group" role="group" :aria-label="part.parent || '裁片'">
          <span>{{ part.parent || '—' }}</span>
          <div class="print-piece-options">
            <button v-for="choice in part.choices" :key="choice.key" type="button" :aria-pressed="choice.partial ? 'mixed' : choice.checked"
              :aria-label="[part.parent, choice.label].filter(Boolean).join(' · ')" @click="emit('toggle', choice.key, !choice.checked)">
              <ElTag :effect="choice.checked ? 'dark' : choice.partial ? 'light' : 'plain'">
                <ElIcon class="piece-check" aria-hidden="true"><Check /></ElIcon>
                {{ choice.label }}<small v-if="choice.partial">（部分已选）</small><small v-if="productCount && choice.bomCount != null && choice.bomCount < productCount">（{{ choice.bomCount }}/{{ productCount }} 份 BOM）</small>
              </ElTag>
            </button>
          </div>
        </div>
      </div>
      <footer><ElButton @click="emit('cancel')">取消</ElButton><ElButton type="primary" @click="emit('confirm')">确定</ElButton></footer>
    </section>
  </div>
</template>

<style scoped>
.print-piece-mask {
  position: absolute;
  inset: 0;
  z-index: 3;
  display: grid;
  place-items: center;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  padding: 8px;
  background: color-mix(in srgb, var(--erp-overlay-scrim-color) 36%, transparent);
}
.print-piece-picker {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: min(800px, 100%);
  min-width: 0;
  max-height: 100%;
  min-height: 0;
  padding: 16px clamp(12px, 2vw, 24px);
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
  background: var(--erp-color-surface);
  box-shadow: 0 4px 16px color-mix(in srgb, var(--erp-shadow-color) 20%, transparent);
  outline: none;
}
.print-piece-picker header, .print-piece-picker footer, .print-piece-options {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px;
}
.print-piece-picker h3 { margin: 0; font-size: 14px; }
.print-piece-picker footer .el-button { min-width: 72px; margin-left: 0; }
.print-piece-list { min-height: 0; overflow: auto; }
.print-piece-columns, .print-piece-group {
  display: grid;
  grid-template-columns: clamp(64px, 22%, 150px) minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
}
.print-piece-columns { color: var(--erp-color-text-secondary); background: var(--erp-table-header-fill); }
.print-piece-group { border-bottom: 1px solid var(--erp-table-grid); }
.print-piece-group > span, .print-piece-options { overflow-wrap: anywhere; }
.print-piece-options { justify-content: flex-start; }
.print-piece-options button { cursor: pointer; max-width: 100%; padding: 0; border: 0; border-radius: 4px; background: transparent; }
.print-piece-options button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.print-piece-options .el-tag { height: auto; min-height: 32px; padding: 4px 10px; white-space: normal; }
.print-piece-options [aria-pressed="false"] .el-tag {
  --el-tag-bg-color: var(--erp-color-surface);
  --el-tag-border-color: var(--erp-color-border);
  --el-tag-text-color: var(--erp-color-text-primary);
}
.print-piece-options [aria-pressed="mixed"] .el-tag {
  --el-tag-bg-color: var(--erp-table-header-fill);
  --el-tag-border-color: var(--erp-color-brand);
  --el-tag-text-color: var(--erp-color-text-primary);
}
.print-piece-options button:hover .el-tag { border-color: var(--erp-color-brand); }
.print-piece-options .piece-check { vertical-align: middle; visibility: hidden; }
.print-piece-options [aria-pressed="true"] .piece-check { visibility: visible; }
</style>
