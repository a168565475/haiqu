<script setup lang="ts">
import { returnSections } from '@/types/materialReturn'
import { compactDecimal } from '@/utils/compactDecimal'

defineProps<{ quantities?: boolean; showSection?: boolean; showProcessing?: boolean; hasNumber?: boolean }>()
</script>

<template>
  <ElTableColumn v-if="showSection" label="分区" width="90"><template #default="{ row }">{{ returnSections[row.section_code as keyof typeof returnSections] }}</template></ElTableColumn>
  <ElTableColumn prop="material_name" label="品名" min-width="145" show-overflow-tooltip />
  <ElTableColumn v-if="hasNumber" prop="material_number" label="物料编号" min-width="115" show-overflow-tooltip />
  <ElTableColumn prop="part_name" label="部位" min-width="108" show-overflow-tooltip />
  <ElTableColumn prop="specification" label="规格" min-width="135" show-overflow-tooltip />
  <ElTableColumn prop="color" label="颜色" min-width="86" show-overflow-tooltip />
  <ElTableColumn v-if="showProcessing" prop="processing_status" label="加工状态" min-width="90" show-overflow-tooltip />
  <ElTableColumn prop="unit" label="单位" width="64" align="center" />
  <template v-if="quantities">
    <ElTableColumn label="原出库" width="88" align="right"><template #default="{ row }">{{ compactDecimal(row.issued_quantity) }}</template></ElTableColumn>
    <ElTableColumn label="已退" width="80" align="right"><template #default="{ row }">{{ compactDecimal(row.returned_quantity) }}</template></ElTableColumn>
    <ElTableColumn label="可退" width="80" align="right"><template #default="{ row }">{{ compactDecimal(row.available_quantity) }}</template></ElTableColumn>
  </template>
  <ElTableColumn label="原仓库 / 库区" min-width="185" show-overflow-tooltip><template #default="{ row }">{{ row.warehouse_name }} / {{ row.zone_name }}</template></ElTableColumn>
  <ElTableColumn prop="issue_number" label="原领料单号" min-width="180" show-overflow-tooltip />
  <ElTableColumn prop="workshop_name" label="领料车间" min-width="105" show-overflow-tooltip />
  <ElTableColumn label="领料归属" min-width="125" show-overflow-tooltip><template #default="{ row }">{{ row.issue_scope === 'TASK_PACKAGING' ? '整单包材' : row.product_name || '—' }}</template></ElTableColumn>
</template>
