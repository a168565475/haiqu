import { computed, reactive, ref, watch, type ComputedRef, type Ref } from 'vue'
import type { AssemblySetCounts, MaterialIssue, MaterialRequirement } from '@/types/materialIssue'
import { assemblySection, issueSetQuantity, uniqueIssueColor, validSetCount } from './materialIssueQuantities'

// 仅接收装配整单已勾选的明细。增减颜色、还原草稿时保留实领数量。
export function useAssemblySetCounts(rows: ComputedRef<MaterialRequirement[]>, selected: Record<string, string>, rawInput: Ref<string>) {
  // 包材跨款共用，按本次实际领取数量填写，不参与原料的按套换算。
  const raw = computed(() => rows.value.filter(row => row.line_type === 'RAW' && row.section_code !== 'PACKAGING'))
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
  const sewingCounts = computed(() => Object.fromEntries([...colors.value.keys()].map(id => [id, sewing.value[id] || ''])))
  watch(() => raw.value.length, (n, before) => { if (before && !n) rawInput.value = '' })
  watch(hasPipe, present => { if (!present) pipe.value = '' })
  watch(colors, options => {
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
  function change(group: 'PIPE' | 'SEWN_PART', text: string, colorId?: string) {
    const value = text.trim()
    if (group === 'PIPE') pipe.value = value
    else if (colorId) sewing.value[colorId] = value
    if (!validSetCount(value)) return
    for (const row of rows.value) {
      if (assemblySection(row) !== group || (group === 'SEWN_PART' && row.product_color_option?.id !== colorId)) continue
      const estimate = issueSetQuantity(row, Number(value), row.product_color_option?.id)
      if (estimate !== null) selected[row.requirement_id] = estimate
    }
  }
  function changeSewing(counts: Record<string, string>) {
    for (const [id, value] of Object.entries(counts)) {
      if (value !== sewingCounts.value[id]) change('SEWN_PART', value, id)
    }
  }
  function restore(issue: MaterialIssue) {
    const saved = issue.assembly_set_counts
    // 旧单只有一个参考数，混色时不能把整单数量复制给每一种颜色。
    const legacy = saved ? '' : String(issue.reference_set_count ?? '')
    if (!raw.value.length) rawInput.value = ''
    pipe.value = hasPipe.value ? String(saved?.pipe ?? legacy) : ''
    sewing.value = {}
    if (legacy && colors.value.size === 1) sewing.value[colors.value.keys().next().value!] = legacy
    for (const row of saved?.sewing || []) sewing.value[row.product_line_id] = String(row.count)
  }
  const payload = computed<AssemblySetCounts>(() => ({
    pipe: hasPipe.value && validSetCount(pipe.value) ? Number(pipe.value) : null,
    sewing: [...colors.value.keys()].flatMap(product_line_id => {
      const value = sewing.value[product_line_id]
      return value && validSetCount(value) ? [{ product_line_id, count: Number(value) }] : []
    }),
  }))
  return reactive({ raw, rawColor, hasPipe, colors, pipe, sewingCounts, error, countFor, change, changeSewing, restore, payload })
}
