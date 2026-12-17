<script setup lang="ts">
import { computed } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue'
import type { issueOrderOverages } from '@/utils/materialIssueQuantities'
import { attributeFields, issueColor, materialValue, specificationValue, tooltipKeys } from './materialIssueDisplay'

const props = defineProps<{
  rows: ReturnType<typeof issueOrderOverages>
  taskNumber?: string
  taskIssue: boolean
  taskMaterials: boolean
  direct: boolean
}>()
const emit = defineEmits<{ decide: [confirmed: boolean] }>()
const title = computed(() => [
  props.taskNumber, props.taskIssue ? '领料超出本任务需求' : '领料超出本产品需求',
].filter(Boolean).join(' · '))
const rows = computed(() => props.rows.map(({ material, ...quantities }) => {
  const part = material.conversion_snapshot?.public_bom_snapshot?.line?.part_name
    || material.conversion_snapshot?.part_name || material.part_names?.join('、')
  return {
    ...quantities, material, part: part && part !== material.material_name ? part : '',
    specification: specificationValue(material, props.taskMaterials),
    color: issueColor(material, props.taskMaterials || material.line_type === 'SEMI'),
  }
}))
const showPart = computed(() => rows.value.some(row => row.part))
</script>

<template>
  <AppWindowDialog :model-value="true" :title="title" :width="showPart ? 1200 : 1080"
    :minimizable="false" :close-on-click-modal="false" @update:model-value="emit('decide', false)">
    <ElTable class="issue-confirm-table" :data="rows" border show-overflow-tooltip max-height="420">
      <ElTableColumn label="品名" min-width="130">
        <template #default="{ row }">
          <BomAttributesTooltip :fields="attributeFields(row.material)" :hide-keys="tooltipKeys">{{ row.material.material_name }}</BomAttributesTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="showPart" label="部位" min-width="120">
        <template #default="{ row }">{{ row.part || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="95">
        <template #default="{ row }">{{ materialValue(row.material) }}</template>
      </ElTableColumn>
      <ElTableColumn label="规格" prop="specification" min-width="175" />
      <ElTableColumn label="颜色" prop="color" min-width="200" />
      <ElTableColumn label="剩余需求" prop="remaining" min-width="120" align="right" />
      <ElTableColumn label="本次领取" prop="requested" min-width="120" align="right" />
      <ElTableColumn label="超出数量" min-width="120" align="right">
        <template #default="{ row }"><strong class="excess">{{ row.excess }}</strong></template>
      </ElTableColumn>
    </ElTable>
    <template #footer>
      <ElButton @click="emit('decide', false)">返回修改</ElButton>
      <ElButton type="primary" @click="emit('decide', true)">{{ direct ? '继续核对' : '确认提交' }}</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.issue-confirm-table :deep(.cell) { white-space: nowrap; }
.excess { color: var(--erp-color-danger); }
</style>
