<script setup lang="ts">
import { computed } from 'vue';
import {
  isRawIssuePipe,
  issueLineQuantityText,
  issuePipeLengthText,
  issueQuantityUnit
} from '@/utils/materialIssueQuantities';
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue';
import type { MaterialIssue, MaterialIssueLine } from '@/types/materialIssue';
import {
  attributeFields,
  isDirectLine,
  materialValue,
  specificationValue,
  tooltipKeys
} from '../../material-issues/materialIssueDisplay';
import { isTaskIssue, lineColor, numberText, overStock, sectionText, usesRoots, wasReturned } from '../issue-lines';

/** 原材料、辅料、包材明细；出库前看可领量，出库后看实领和退料 */
const props = defineProps<{ issue: MaterialIssue; lines: MaterialIssueLine[] }>();

const issued = computed(() => props.issue.status === 'ISSUED');
const byRoot = computed(() => usesRoots(props.issue));
const hasPipe = computed(() => props.lines.some(isRawIssuePipe));
const hasReturns = computed(() => props.lines.some(wasReturned));
const showPending = computed(
  () => props.issue.stock_mode === 'PUBLIC_V2' || props.lines.some(row => row.section_code === 'PACKAGING')
);
const amount = (row: MaterialIssueLine, value: string | null | undefined) =>
  issueLineQuantityText(value, row, byRoot.value);

function pipeDeduction(row: MaterialIssueLine) {
  if (isDirectLine(row)) return `${numberText(row.requested_quantity)} ${row.unit} · 裁剪车间直交，不扣库存`;
  if (!isRawIssuePipe(row)) return '—';
  return `${numberText(row.requested_quantity)} 支 → ${numberText(row.bar_count)} 根`;
}
</script>

<template>
  <ElTable :data="lines" row-key="id" empty-text="本次没有原材料领料明细">
    <ElTableColumn type="index" label="序号" width="52" align="center" />
    <ElTableColumn label="物料 / 部位" min-width="130">
      <template #default="{ row }">
        <BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">
          {{ row.conversion_snapshot?.part_name || row.material_name }}
        </BomAttributesTooltip>
      </template>
    </ElTableColumn>
    <ElTableColumn label="物料分类" width="88">
      <template #default="{ row }">{{ sectionText(row.section_code) }}</template>
    </ElTableColumn>
    <ElTableColumn label="材质" min-width="90">
      <template #default="{ row }">{{ materialValue(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="规格" min-width="120">
      <template #default="{ row }">{{ specificationValue(row) }}</template>
    </ElTableColumn>
    <template v-if="byRoot && hasPipe">
      <ElTableColumn label="原管长度" width="84" align="right">
        <template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template>
      </ElTableColumn>
      <ElTableColumn label="切割长度" width="88" align="right">
        <template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template>
      </ElTableColumn>
    </template>
    <ElTableColumn label="颜色" min-width="96">
      <template #default="{ row }">{{ lineColor(issue, row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="单位" width="56" align="center">
      <template #default="{ row }">{{ issueQuantityUnit(row, byRoot) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="!byRoot && hasPipe" label="管材扣库换算" min-width="180">
      <template #default="{ row }">{{ pipeDeduction(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本订单需求" width="96" align="right">
      <template #default="{ row }">{{ amount(row, row.required_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn :label="issued ? '累计厂内已领' : '厂内已领'" :width="issued ? 108 : 84" align="right">
      <template #default="{ row }">{{ amount(row, row.internal_issued_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn :label="issued ? '累计委外已发' : '委外已发'" :width="issued ? 108 : 84" align="right">
      <template #default="{ row }">{{ amount(row, row.outsourcing_issued_quantity) }}</template>
    </ElTableColumn>
    <template v-if="issued">
      <ElTableColumn :label="isTaskIssue(issue) ? '整单剩余需求' : 'BOM剩余参考'" width="108" align="right">
        <template #default="{ row }">{{ amount(row, row.order_remaining) }}</template>
      </ElTableColumn>
      <template v-if="hasReturns">
        <ElTableColumn label="累计已退" width="84" align="right">
          <template #default="{ row }">{{ amount(row, row.returned_quantity) }}</template>
        </ElTableColumn>
        <ElTableColumn label="净领数量" width="84" align="right">
          <template #default="{ row }">{{ amount(row, row.net_issued_quantity) }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="本次实领" width="96" align="right" fixed="right">
        <template #default="{ row }">
          <strong class="font-600">{{ amount(row, row.issued_quantity) }}</strong>
        </template>
      </ElTableColumn>
    </template>
    <template v-else>
      <ElTableColumn v-if="showPending" label="本订单待审核" width="108" align="right">
        <template #default="{ row }">{{ amount(row, row.pending_issue_quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="公共可用库存" width="108" align="right">
        <template #default="{ row }">
          <span :class="{ 'text-danger': overStock(row) }">{{ amount(row, row.available_stock) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="本次可领" width="88" align="right" fixed="right">
        <template #default="{ row }">
          <span :class="{ 'text-danger': overStock(row) }">{{ amount(row, row.max_issue_quantity) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="本次领取" width="96" align="right" fixed="right">
        <template #default="{ row }">
          <strong class="font-600" :class="{ 'text-danger': overStock(row) }">
            {{ amount(row, row.requested_quantity) }}
          </strong>
        </template>
      </ElTableColumn>
    </template>
  </ElTable>
</template>
