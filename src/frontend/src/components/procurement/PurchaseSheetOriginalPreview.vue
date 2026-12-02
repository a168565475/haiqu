<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import type { PurchaseSheetPreview } from '@/types/purchaseOrder'

const props = defineProps<{ preview: PurchaseSheetPreview; changes?: Record<string, string> | null; disabled?: boolean; restoredCells: Set<string>; selectedCell: string }>()
const emit = defineEmits<{ edit: [address: string, value: string, original: string]; selectCell: [address: string] }>()
const container = ref<HTMLElement>()
const availableWidth = ref(800)
let observer: ResizeObserver | undefined
const pageWidth = computed(() => props.preview.width + props.preview.margins.left + props.preview.margins.right)
const scale = computed(() => Math.min(1, Math.max(0.1, (availableWidth.value - 24) / pageWidth.value)))
const pageStyle = computed(() => ({
  width: `${pageWidth.value}px`,
  padding: `${props.preview.margins.top}px ${props.preview.margins.right}px ${props.preview.margins.bottom}px ${props.preview.margins.left}px`,
  zoom: scale.value,
}))
watch(container, element => {
  observer?.disconnect()
  if (!element || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(() => { availableWidth.value = element.clientWidth })
  observer.observe(element)
  availableWidth.value = element.clientWidth
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <div ref="container" class="original-preview" aria-label="采购表 Excel 版式">
    <article class="original-page" :style="pageStyle">
      <div class="original-sheet" :style="{ width: `${preview.width}px` }">
        <table aria-label="供应商采购表" :style="{ width: `${preview.width}px` }">
          <colgroup><col v-for="(width, index) in preview.columns" :key="index" :style="{ width: `${width}px`, visibility: width ? undefined : 'collapse' }"></colgroup>
          <tbody><tr v-for="(row, index) in preview.rows" :key="index" :style="{ height: `${row.height}px`, visibility: row.height ? undefined : 'collapse' }">
            <td v-for="cell in row.cells" :key="cell.address" :data-cell="cell.address" :rowspan="cell.rowspan" :colspan="cell.colspan" :style="cell.style as CSSProperties" :class="{ 'editable-cell': changes && cell.editable }">
              <textarea v-if="changes && cell.editable" class="cell-input" :class="{ selected: selectedCell === cell.address }" rows="1" :aria-label="`编辑 ${cell.address}`" :disabled="disabled"
                :value="restoredCells.has(cell.address) ? '' : changes[cell.address] ?? cell.editValue" :style="cell.runs[0]?.style as CSSProperties"
                :readonly="restoredCells.has(cell.address)" :placeholder="restoredCells.has(cell.address) ? '保存后显示原表内容' : undefined" @focus="emit('selectCell', cell.address)"
                @input="emit('edit', cell.address, ($event.target as HTMLTextAreaElement).value, cell.editValue)" />
              <span v-if="changes && restoredCells.has(cell.address)" class="draft-text">保存后显示原表内容</span>
              <span v-else-if="changes && Object.hasOwn(changes, cell.address)" class="draft-text" :style="cell.runs[0]?.style as CSSProperties">{{ changes[cell.address] }}</span>
              <template v-else><span v-for="(run, i) in cell.runs" :key="i" :style="run.style as CSSProperties">{{ run.text }}</span></template>
            </td>
          </tr></tbody>
        </table>
        <img v-for="(picture, index) in preview.images" :key="index" :src="picture.src" alt="采购表图片" :style="{ left: `${picture.left}px`, top: `${picture.top}px`, width: `${picture.width}px`, height: `${picture.height}px` }">
      </div>
    </article>
  </div>
</template>

<style scoped>
.original-preview { width: 100%; min-width: 0; padding: 12px 0; }
.original-page { box-sizing: border-box; margin: 0 auto; background: #fff; color: #000; }
.original-sheet { position: relative; }
table { border-collapse: collapse; table-layout: fixed; border: none; }
td { box-sizing: border-box; padding: 0 2px; overflow-wrap: anywhere; }
.editable-cell { position: relative; }
.draft-text { white-space: pre-wrap; }
.cell-input { display: block; box-sizing: border-box; width: 100%; min-height: 1.3em; margin: 0; padding: 1px 2px; resize: vertical; field-sizing: content; color: inherit; background: transparent; border: 0; border-radius: 2px; outline: 1px dashed var(--el-border-color-dark); outline-offset: -1px; font: inherit; text-align: inherit; }
.cell-input:not(:focus) { position: absolute; inset: 0; height: 100%; min-height: 0; opacity: 0; cursor: text; resize: none; }
.cell-input:focus ~ span { display: none; }
.cell-input:focus,.editable-cell:has(.cell-input.selected:not(:focus)) { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
img { position: absolute; object-fit: contain; pointer-events: none; }
</style>
