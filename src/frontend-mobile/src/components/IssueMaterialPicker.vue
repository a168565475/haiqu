<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Button as VanButton, Popup as VanPopup } from 'vant'
import type { MaterialRequirement } from '@/types/materialIssue'
import { issueLineQuantityText } from '@/utils/materialQuantities'

const props = defineProps<{ rows: MaterialRequirement[]; selected: Record<string, string>; pipeInRoots: boolean }>()
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ confirm: [ids: Set<string>] }>()
const picked = ref(new Set<string>())
const groups = { RAW: '原材料', SEMI: '半成品' } as const
const group = ref<MaterialRequirement['line_type']>('RAW')
const rowsInGroup = computed(() => props.rows.filter(row => row.line_type === group.value))

watch(show, open => {
  if (open) {
    picked.value = new Set(Object.keys(props.selected))
    group.value = props.rows.some(row => row.line_type === 'RAW') ? 'RAW' : props.rows[0]?.line_type || 'RAW'
  }
}, { immediate: true })
</script>

<template>
  <VanPopup v-model:show="show" position="bottom" round teleport="body" safe-area-inset-bottom close-on-popstate
    class="issue-material-picker" role="dialog" aria-label="选择领料物料" aria-modal="true" @keydown.esc="show = false">
    <header><h2>选择领料物料</h2><button type="button" @click="show = false">取消</button></header>
    <div class="picker-tabs" role="tablist" aria-label="物料类别">
      <button v-for="(name, key) in groups" :key="key" type="button" role="tab" :aria-selected="group === key"
        @click="group = key">{{ name }}</button>
    </div>
    <div :key="group" class="picker-options" role="tabpanel" :aria-label="groups[group]">
      <label v-for="row in rowsInGroup" :key="row.requirement_id" :data-in-stock="Number(row.max_issue_quantity) > 0 && !row.validation_errors.length"
        :data-parts="[row.material_name, ...(row.part_names || []), row.conversion_snapshot?.part_name].filter(Boolean).join(' ')">
        <input v-model="picked" type="checkbox" :value="row.requirement_id" :aria-label="`选择${row.material_name}`">
        <span>
          <strong>{{ row.material_name }}</strong>
          <small>{{ [row.material_number, row.specification, row.color, row.parent_part_name, row.completed_craft, row.warehouse_zone].filter(Boolean).join(' · ') }}</small>
        </span>
        <span class="picker-availability">
          <small>本次可领 {{ issueLineQuantityText(row.max_issue_quantity, row, pipeInRoots, true) }}</small>
          <small v-if="row.direct_available_quantity != null">可直交 {{ issueLineQuantityText(row.direct_available_quantity, row, pipeInRoots, true) }}</small>
        </span>
      </label>
      <p v-if="!rowsInGroup.length">当前没有可选的{{ groups[group] }}</p>
    </div>
    <footer><span>已选 {{ picked.size }} 项</span><VanButton type="primary" @click="emit('confirm', picked); show = false">确认选择</VanButton></footer>
  </VanPopup>
</template>

<style scoped>
.issue-material-picker { width: min(100%, 640px); margin-inline: auto; right: 0; color: var(--mobile-text); }
header, footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 16px; }
h2 { margin: 0; font-size: 18px; }
header button, .picker-tabs button { min-height: 44px; border: 0; background: transparent; color: var(--mobile-muted); font: inherit; cursor: pointer; }
.picker-tabs { display: grid; grid-template-columns: 1fr 1fr; border-bottom: 1px solid var(--mobile-border); }
.picker-tabs [aria-selected=true] { font-weight: 600; color: var(--mobile-primary); box-shadow: inset 0 -2px var(--mobile-primary); }
.picker-options { max-height: 52dvh; overflow-y: auto; overscroll-behavior: contain; }
.picker-options label { display: grid; grid-template-columns: 20px minmax(0, 1fr) fit-content(42%); align-items: center; gap: 12px; min-height: 48px; padding: 10px 16px; cursor: pointer; border-bottom: 1px solid var(--mobile-border); }
.picker-options input { width: 20px; height: 20px; margin: 0; accent-color: var(--mobile-primary); }
.picker-options label span { min-width: 0; overflow-wrap: anywhere; }
.picker-options small { display: block; color: var(--mobile-muted); }
.picker-availability { text-align: right; font-variant-numeric: tabular-nums; }
.picker-options p { padding: 12px 16px; color: var(--mobile-muted); }
footer { border-top: 1px solid var(--mobile-border); }
</style>
