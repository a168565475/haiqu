<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatWageMoney } from '@/utils/wageMoney';
import { wageOrderQuantity } from '@/utils/wageOrderQuantity';
import StatusTag from '@/components/list/status-tag.vue';
import CuttingGroupCell from '@/components/workshop/CuttingGroupCell.vue';
import WageLineColorCell from '@/components/workshop/WageLineColorCell.vue';
import type { WageScheme } from '@/types/workshopReporting';

const props = defineProps<{ scheme: WageScheme }>();

/** 只有裁剪和车缝区分按套、按片 */
const showCountingMode = computed(() => ['CUTTING', 'SEWING'].includes(props.scheme.scope_craft?.plan_category || ''));
</script>

<template>
  <ElTable :data="scheme.lines" class="scheme-lines">
    <ElTableColumn label="名称 / 部位" min-width="180" fixed="left">
      <template #default="{ row }">
        <CuttingGroupCell
          single-line
          :label="row.display_label || row.display_name"
          :components="row.cutting_summary ?? row.cutting_components"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="112">
      <template #default="{ row }"><WageLineColorCell :line="row" /></template>
    </ElTableColumn>
    <ElTableColumn label="订单量" min-width="96" align="right" show-overflow-tooltip>
      <template #default="{ row }">{{ wageOrderQuantity(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="operation_name" label="申报工序" min-width="112" show-overflow-tooltip />
    <ElTableColumn v-if="showCountingMode" label="计数方式" width="80">
      <template #default="{ row }">{{ row.counting_mode === 'GROUP' ? '按套' : row.counting_mode_display }}</template>
    </ElTableColumn>
    <ElTableColumn label="应做数量" width="96" align="right">
      <template #default="{ row }">{{ compactDecimal(row.required_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn label="制作工序描述" min-width="136" show-overflow-tooltip>
      <template #default="{ row }">{{ row.production_description || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="单价" width="76" align="right">
      <template #default="{ row }">{{ formatWageMoney(row.unit_price ?? row.declared_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="每件做几次" width="88" align="right">
      <template #default="{ row }">{{ row.times_per_product ?? 1 }}</template>
    </ElTableColumn>
    <ElTableColumn label="每件工价" width="84" align="right">
      <template #default="{ row }">
        <strong class="font-600">{{ formatWageMoney(row.declared_price) }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn label="以往工价" width="84" align="right">
      <template #default="{ row }">{{ formatWageMoney(row.previous_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="修改工价" width="84" align="right">
      <template #default="{ row }">{{ formatWageMoney(row.revised_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="72">
      <template #default="{ row }">
        <StatusTag v-if="row.status === 'ACTIVE'" tone="done" label="正常" />
        <StatusTag v-else tone="danger" label="作废" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="备注" min-width="112" show-overflow-tooltip>
      <template #default="{ row }">{{ row.note || '—' }}</template>
    </ElTableColumn>
    <template #empty>暂无工价明细</template>
  </ElTable>
</template>

<style scoped lang="scss">
.scheme-lines {
  :deep(.cell) {
    padding: 0 10px;
  }

  // 共用的颜色单元格写死 14px，和本表文字对齐
  :deep(.product-list-summary),
  :deep(.product-list-summary__count) {
    font-size: 13px;
  }
}
</style>
