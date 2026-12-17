import { computed, reactive, ref, watch, type ComputedRef, type Ref } from 'vue'
import type { AssemblySetCounts, MaterialIssue, MaterialRequirement } from '@/types/materialIssue'
import { assemblySection, estimateIssueQuantity, uniqueIssueColor, validSetCount } from './materialQuantities'

// 仅接收装配整单已勾选的明细。切换颜色和还原草稿只切换参考数，不重算手填数量。
export function useAssemblySetCounts(rows: ComputedRef<MaterialRequirement[]>, selected: Record<string, string>, rawInput: Ref<string>) {
  const raw = computed(() => rows.value.filter(row => assemblySection(row) === 'RAW'))
  const rawColor = computed(() => uniqueIssueColor(raw.value))
  const hasPipe = computed(() => rows.value.some(row => assemblySection(row) === 'PIPE'))
  const colors = computed(() => {
    const options = new Map<string, string>()
    for (const row of rows.value) {
      const option = row.product_color_option
      if (option && assemblySection(row) === 'SEWN_PART') options.set(option.id, option.label)
    }
    return options
  })
  const pipe = ref('')
  const sewing = ref<Record<string, string>>({})
  const chosenColor = ref('')
  const color = computed(() => colors.value.has(chosenColor.value) ? chosenColor.value : colors.value.keys().next().value || '')
  const sewingInput = computed(() => sewing.value[color.value] || '')
  watch(() => raw.value.length, (n, before) => { if (before && !n) rawInput.value = '' })
  watch(hasPipe, present => { if (!present) pipe.value = '' })
  watch(colors, options => {
    if (!options.has(chosenColor.value)) chosenColor.value = ''
    for (const id of Object.keys(sewing.value)) if (!options.has(id)) delete sewing.value[id]
  })

  const error = computed(() => {
    if (hasPipe.value && pipe.value && !validSetCount(pipe.value)) return '管材按订单数量须为 1 至 2147483647 的整数。'
    for (const [id, label] of colors.value) {
      const value = sewing.value[id]
      if (value && !validSetCount(value)) return '车缝' + label + '按订单数量须为 1 至 2147483647 的整数。'
    }
    return ''
  })
  function countFor(row: MaterialRequirement) {
    const group = assemblySection(row)
    const value = group === 'PIPE' ? pipe.value : group === 'SEWN_PART' ? sewing.value[row.product_color_option?.id || ''] : ''
    return value && validSetCount(value) ? Number(value) : null
  }
  function change(group: 'PIPE' | 'SEWN_PART', text: string) {
    const value = text.trim()
    if (group === 'PIPE') pipe.value = value
    else if (color.value) sewing.value[color.value] = value
    if (!validSetCount(value)) return
    for (const row of rows.value) {
      if (assemblySection(row) !== group || (group === 'SEWN_PART' && row.product_color_option?.id !== color.value)) continue
      const estimate = estimateIssueQuantity(row, value, row.product_color_option?.id)
      if (estimate !== null) selected[row.requirement_id] = estimate
    }
  }
  function restore(issue: MaterialIssue) {
    const saved = issue.assembly_set_counts
    // 旧单只有一个参考数，混色时不能把整单数量复制给每一种颜色。
    const legacy = saved ? '' : String(issue.reference_set_count ?? '')
    if (!raw.value.length) rawInput.value = ''
    pipe.value = hasPipe.value ? String(saved?.pipe ?? legacy) : ''
    sewing.value = {}
    chosenColor.value = ''
    if (legacy && colors.value.size === 1) sewing.value[color.value] = legacy
    for (const row of saved?.sewing || []) sewing.value[row.product_line_id] = String(row.count)
  }
  const payload = computed<AssemblySetCounts>(() => ({
    pipe: hasPipe.value && validSetCount(pipe.value) ? Number(pipe.value) : null,
    sewing: [...colors.value.keys()].flatMap(product_line_id => {
      const value = sewing.value[product_line_id]
      return value && validSetCount(value) ? [{ product_line_id, count: Number(value) }] : []
    }),
  }))
  return reactive({ raw, rawColor, hasPipe, colors, color, chosenColor, pipe, sewingInput, error, countFor, change, restore, payload })
}
