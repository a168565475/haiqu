<script setup lang="ts">
import { computed } from 'vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import type { OutboundDocument, OutboundLine } from '@/types/outboundDocument'
import { formatScheduleQuantity } from '@/utils/scheduleExecution'
import OutboundSummary from './OutboundSummary.vue'

const props = defineProps<{ document: OutboundDocument }>()
const groups = computed(() => {
  const sections = [
    { key: 'RAW', label: '材料', title: '品名' },
    { key: 'PIPE', label: '管材', title: '管材名称' },
    { key: 'CUT_PIECE', label: '裁片', title: '裁片' },
    { key: 'SEWN_PART', label: '车缝部位', title: '部位' },
    { key: 'OTHER', label: '半成品', title: '部位' },
  ]
  function section(row: OutboundLine) {
    if (!row.kind) return 'RAW'
    if (row.kind === 'CUTTING') return 'CUT_PIECE'
    return sections.some(item => item.key === row.kind) ? row.kind : 'OTHER'
  }
  return sections.map(item => {
    const rows = props.document.lines.filter(line => section(line) === item.key)
    const showColor = rows.some(row => row.product_color)
    let colorLabel = showColor ? '实物颜色' : '颜色'
    if (item.key === 'PIPE') {
      colorLabel = rows.every(row => row.stage === '喷塑完成' && !row.spray_color) ? '喷塑颜色' : '管材颜色'
    }
    return {
      ...item, rows, showProduct: new Set(rows.map(row => row.product)).size > 1,
      colorLabel, showColor, showSpray: rows.some(row => row.spray_color),
      showFactory: rows.some(row => row.counterparty), showThickness: rows.some(row => row.thickness),
      showNote: rows.some(row => row.note), showMaterial: rows.some(row => row.material),
      showStage: rows.some(row => row.stage),
    }
  }).filter(item => item.rows.length)
})
</script>

<template>
  <section v-for="group in groups" :key="group.key" class="outbound-lines">
    <h3>{{ group.label }}出库明细</h3>
    <ElTable :data="group.rows" border>
      <ElTableColumn :label="group.title" min-width="135" show-overflow-tooltip>
        <template #default="{ row }"><ProcessingMaterialDetails :materials="row">{{ row.item_name || '—' }}</ProcessingMaterialDetails></template>
      </ElTableColumn>
      <ElTableColumn v-if="group.showProduct" label="产品" prop="product" min-width="105" show-overflow-tooltip />
      <ElTableColumn v-if="group.showColor" label="产品颜色" prop="product_color" min-width="100" show-overflow-tooltip />
      <ElTableColumn v-if="group.showMaterial" label="材质" prop="material" min-width="100" show-overflow-tooltip />
      <ElTableColumn label="规格" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.specification || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="group.showThickness" label="厚度" prop="thickness" width="78" show-overflow-tooltip />
      <ElTableColumn :label="group.colorLabel" prop="color" min-width="110" show-overflow-tooltip />
      <ElTableColumn v-if="group.showSpray" label="喷塑颜色" prop="spray_color" min-width="105" show-overflow-tooltip />
      <ElTableColumn v-if="group.showStage" label="加工阶段" prop="stage" min-width="100" show-overflow-tooltip />
      <ElTableColumn label="仓库 / 库区" min-width="178" show-overflow-tooltip>
        <template #default="{ row }">{{ row.warehouse }} / {{ row.zone }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="group.showFactory" label="加工厂" prop="counterparty" min-width="150" show-overflow-tooltip />
      <ElTableColumn label="原单号" min-width="190">
        <template #default="{ row }"><OutboundSummary :lines="[row]" trace /></template>
      </ElTableColumn>
      <ElTableColumn v-if="group.showNote" label="备注" prop="note" min-width="120" show-overflow-tooltip />
      <ElTableColumn label="出库数量" min-width="112" align="right" fixed="right">
        <template #default="{ row }">{{ formatScheduleQuantity(row.quantity, row.unit) }}</template>
      </ElTableColumn>
    </ElTable>
  </section>
</template>

<style scoped>
.outbound-lines h3 { margin: 18px 0 10px; font-size: 14px; }
</style>
