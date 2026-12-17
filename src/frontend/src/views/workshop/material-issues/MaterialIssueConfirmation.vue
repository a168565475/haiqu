<script setup lang="ts">
import { computed } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue'
import type { MaterialIssue, MaterialIssueLine, MaterialIssuePreviewLine } from '@/types/materialIssue'
import { isRawIssuePipe, issueLineQuantityText, issuePipeLengthText, issueQuantityText } from '@/utils/materialIssueQuantities'
import { attributeFields, isDirectLine, issueColor, materialValue, specificationValue, tooltipKeys } from './materialIssueDisplay'

type ConfirmationRow = MaterialIssuePreviewLine & Pick<MaterialIssueLine, 'line_type' | 'unit' | 'requested_quantity'>
const confirmVisible = defineModel<boolean>({ required: true })
const props = defineProps<{
  rows: ConfirmationRow[]
  assemblyTubes?: MaterialIssue['assembly_tubes']
  pipeInRoots: boolean
  taskIssue: boolean
  acting: boolean
  previewReady: boolean
  previewError: string
  direct?: boolean
  summary?: string
}>()
const emit = defineEmits<{ refresh: [], confirm: [] }>()
const showPipeLength = computed(() => props.pipeInRoots && props.rows.some(isRawIssuePipe))
const rootPipe = (row: ConfirmationRow) => props.pipeInRoots && isRawIssuePipe(row)
const lineQuantity = (row: ConfirmationRow, value: string | null | undefined, withUnit = false) =>
  issueLineQuantityText(value, row, props.pipeInRoots, withUnit)
const numberText = (value: string | null | undefined) => value == null ? '—' : issueQuantityText(value)
</script>

<template>
  <AppWindowDialog v-model="confirmVisible" title="仓库确认出库" :width="1200" :height="650" :minimizable="!direct" :show-close="!acting" :close-on-click-modal="!acting" :close-on-press-escape="!acting">
    <ElAlert v-if="previewError" :title="previewError" type="error" :closable="false" />
    <p v-if="direct">{{ summary }}</p>
    <p v-else-if="rows.some(row => row.section_code === 'PACKAGING')">请核对每项物料和数量。包材可领量同时受可用库存和整单剩余需求限制。确认时重新检查库存和来源，任一明细失败均不会部分扣账。</p>
    <p v-else>请核对每项物料和数量。本次可领是扣除其他占用后的合格库存，BOM 剩余仅供参考；确认时重新检查库存和来源，任一明细失败均不会部分扣账。</p>
    <ElTable v-if="assemblyTubes" :data="assemblyTubes" border data-testid="issue-live-preview"><ElTableColumn prop="name" label="管件" /><ElTableColumn prop="specification" label="规格" min-width="235" /><ElTableColumn prop="color" label="喷塑色" min-width="110" /><ElTableColumn prop="requested_quantity" label="本次合并出库（支）" /></ElTable>
    <ElTable v-else class="issue-confirm-table" :data="rows" border show-overflow-tooltip max-height="420" data-testid="issue-live-preview">
      <ElTableColumn label="分区 / 物料部位" min-width="220"><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.line_type === 'SEMI' ? '半成品' : '原材料' }} · {{ row.conversion_snapshot?.part_name || row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
      <ElTableColumn label="材质" min-width="110"><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
      <ElTableColumn label="规格" min-width="220"><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
      <template v-if="showPipeLength">
        <ElTableColumn label="原管长度" width="112" align="center"><template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template></ElTableColumn>
        <ElTableColumn label="切割长度" width="128" align="center"><template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template></ElTableColumn>
      </template>
      <ElTableColumn label="颜色" min-width="100"><template #default="{ row }">{{ issueColor(row, row.line_type === 'SEMI' || taskIssue) }}</template></ElTableColumn>
      <ElTableColumn :label="direct ? '实发数量' : '申请数量'" width="150"><template #default="{ row }">{{ lineQuantity(row, row.requested_quantity, true) }}</template></ElTableColumn>
      <ElTableColumn label="来源可用量" min-width="120"><template #default="{ row }">{{ lineQuantity(row, isDirectLine(row) ? row.direct_available_quantity ?? row.max_issue_quantity : row.available_stock, true) }}</template></ElTableColumn>
      <ElTableColumn label="本订单剩余" min-width="120"><template #default="{ row }">{{ lineQuantity(row, row.order_remaining, true) }}</template></ElTableColumn>
      <ElTableColumn label="本次可领" min-width="120"><template #default="{ row }">{{ lineQuantity(row, direct && isDirectLine(row) ? row.direct_available_quantity : row.max_issue_quantity, true) }}</template></ElTableColumn>
      <ElTableColumn label="预计扣库" min-width="230"><template #default="{ row }"><span v-if="isDirectLine(row)">{{ numberText(row.requested_quantity) }} {{ row.unit }} · 裁剪车间直交，不扣库存</span><span v-else-if="rootPipe(row)">{{ numberText(row.bar_count) }} 根</span><span v-else-if="isRawIssuePipe(row)">{{ numberText(row.requested_quantity) }} 支 → {{ numberText(row.bar_count) }} 根</span><span v-else>{{ numberText(row.requested_quantity) }} {{ row.unit }} · {{ row.warehouse_zone || '合格公共库存' }}</span></template></ElTableColumn>
    </ElTable>
    <template #footer><ElButton :disabled="acting" @click="confirmVisible = false">取消</ElButton><ElButton :disabled="acting" @click="emit('refresh')">重新核对</ElButton><ElButton type="primary" :loading="acting" :disabled="acting || !previewReady || Boolean(previewError)" @click="emit('confirm')">确认出库</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped>
.issue-confirm-table :deep(.cell) { white-space: nowrap; }
</style>
