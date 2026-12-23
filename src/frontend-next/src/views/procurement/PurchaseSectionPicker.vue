<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Check } from '@element-plus/icons-vue'

const props = defineProps<{
  sections: Map<string, number>
  selected: string[] | null
  hasSavedOrders: boolean
}>()
const emit = defineEmits<{ cancel: []; apply: [sections: string[] | null] }>()
const panel = ref<HTMLElement | null>(null)
const picked = ref(new Set(props.selected?.filter(title => props.sections.has(title)) ?? props.sections.keys()))
const allPicked = computed(() => [...props.sections.keys()].every(title => picked.value.has(title)))
const count = computed(() => [...props.sections].reduce((sum, [title, size]) =>
  sum + (picked.value.has(title) ? size : 0), 0))

function toggle(title: string) {
  if (picked.value.has(title)) picked.value.delete(title)
  else picked.value.add(title)
}

onMounted(() => panel.value?.focus({ preventScroll: true }))
</script>

<template>
  <div class="section-mask">
    <section ref="panel" class="section-picker" role="dialog" aria-label="选择采购分区" tabindex="-1" @keydown.esc.stop="emit('cancel')">
      <header><h3>选择采购分区</h3><span>已选 {{ count }} 项材料</span></header>
      <div class="section-list">
        <div class="section-columns" aria-hidden="true"><span>采购范围</span><span>分区（可多选）</span></div>
        <div class="section-group" role="group" aria-label="采购分区">
          <div class="section-options">
            <button type="button" aria-label="全部分区" :aria-pressed="allPicked" @click="picked = new Set(allPicked ? [] : sections.keys())">
              <ElTag :effect="allPicked ? 'dark' : 'plain'">
                <ElIcon class="section-check" aria-hidden="true"><Check /></ElIcon>
                全部分区
              </ElTag>
            </button>
          </div>
          <div class="section-options">
            <button v-for="[title, size] in sections" :key="title" type="button"
              :aria-label="title + ' · ' + size + ' 项'" :aria-pressed="picked.has(title)" @click="toggle(title)">
              <ElTag :effect="picked.has(title) ? 'dark' : 'plain'">
                <ElIcon class="section-check" aria-hidden="true"><Check /></ElIcon>
                {{ title }} · {{ size }} 项
              </ElTag>
            </button>
          </div>
        </div>
      </div>
      <p v-if="hasSavedOrders">分区仅控制待填写材料，已按供应商保存的草稿仍会一起确认。</p>
      <footer>
        <ElButton @click="emit('cancel')">取消</ElButton>
        <ElButton type="primary" :disabled="!count" @click="emit('apply', allPicked ? null : [...picked])">确定</ElButton>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.section-mask {
  position: absolute; inset: 0; z-index: 3; display: grid; place-items: center;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr); padding: 8px;
  background: color-mix(in srgb, var(--erp-overlay-scrim-color) 36%, transparent);
}
.section-picker {
  box-sizing: border-box; display: flex; flex-direction: column; gap: 12px; width: min(800px, 100%);
  min-width: 0; min-height: 0; max-height: 100%; padding: 16px clamp(12px, 2vw, 24px);
  border: 1px solid var(--erp-color-border); border-radius: 8px;
  background: var(--erp-color-surface); box-shadow: 0 4px 16px color-mix(in srgb, var(--erp-shadow-color) 20%, transparent);
  outline: none;
}
header, footer, .section-options { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 8px; }
h3 { margin: 0; font-size: 14px; }
header span, p { margin: 0; color: var(--erp-color-text-secondary); font-size: 12px; text-align: center; }
.section-list { min-height: 0; overflow: auto; font-size: 12px; }
.section-columns, .section-group {
  display: grid; grid-template-columns: 96px minmax(0, 1fr);
  align-items: center; gap: 12px; padding: 8px 12px;
}
.section-columns { color: var(--erp-color-text-secondary); background: var(--erp-table-header-fill); }
.section-group { border-bottom: 1px solid var(--erp-table-grid); }
.section-options { justify-content: flex-start; overflow-wrap: anywhere; }
.section-options button { cursor: pointer; max-width: 100%; padding: 0; border: 0; border-radius: 4px; background: transparent; }
.section-options button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
/* 这里是可点击选项，覆盖采购页状态标签的 24px 紧凑样式。 */
.section-options button .el-tag {
  height: auto !important; min-height: 32px !important; line-height: 1 !important;
  padding: 4px 10px; white-space: normal;
}
.section-options [aria-pressed="false"] .el-tag {
  --el-tag-bg-color: var(--erp-color-surface); --el-tag-border-color: var(--erp-color-border);
  --el-tag-text-color: var(--erp-color-text-primary);
}
.section-options button:hover .el-tag { border-color: var(--erp-color-brand); }
.section-options .section-check { vertical-align: middle; visibility: hidden; }
.section-options [aria-pressed="true"] .section-check { visibility: visible; }
footer .el-button { min-width: 72px; margin-left: 0; font-size: 12px; }
</style>
