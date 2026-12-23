<script setup lang="ts">
import { computed } from 'vue';
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue';
import type { MaterialIssue, MaterialIssueLine } from '@/types/materialIssue';
import {
  attributeFields,
  isDirectLine,
  materialValue,
  specificationValue,
  tooltipKeys
} from '../../material-issues/materialIssueDisplay';
import { isPublicLine, isSewingIssue, isTaskIssue, lineColor, numberText, wasReturned } from '../issue-lines';

/** 裁片、部位和管材半成品明细。旧库存单没有订单需求，库存快照存在别的字段 */
const props = defineProps<{ issue: MaterialIssue; lines: MaterialIssueLine[] }>();

const issued = computed(() => props.issue.status === 'ISSUED');
const sewing = computed(() => isSewingIssue(props.issue));
const hasPublic = computed(() => props.lines.some(line => isPublicLine(props.issue, line)));
const hasDirect = computed(() => props.lines.some(isDirectLine));
const hasReturns = computed(() => props.lines.some(wasReturned));

const orderColumns = [
  { label: '本订单需求', field: 'required_quantity', width: 96 },
  { label: '本订单已领', field: 'internal_issued_quantity', width: 96 },
  { label: '本订单待审核', field: 'pending_issue_quantity', width: 108 },
  { label: '本订单剩余', field: 'order_remaining', width: 96 }
] as const;
const orderAmount = (row: MaterialIssueLine, field: (typeof orderColumns)[number]['field']) =>
  isPublicLine(props.issue, row) ? numberText(row[field]) : '—';

function stockBefore(row: MaterialIssueLine) {
  if (isDirectLine(row)) return '不扣库存';
  if (!issued.value) return numberText(row.available_stock);
  return numberText(isPublicLine(props.issue, row) ? row.stock_before : row.required_quantity);
}

const stockAfter = (row: MaterialIssueLine) =>
  numberText(isPublicLine(props.issue, row) ? row.stock_after : row.order_remaining);

function deduction(row: MaterialIssueLine) {
  if (isDirectLine(row)) return '不扣库存';
  return numberText(issued.value ? row.issued_quantity : row.requested_quantity);
}
</script>

<template>
  <ElTable :data="lines" row-key="id">
    <ElTableColumn v-if="isTaskIssue(issue)" type="index" label="序号" width="52" align="center" />
    <ElTableColumn
      v-if="issue.assembly_products"
      prop="assembly_product_label"
      label="产品款色"
      min-width="150"
      show-overflow-tooltip
    />
    <ElTableColumn :label="sewing ? '裁片名称' : '半成品 / 部位'" min-width="140">
      <template #default="{ row }">
        <BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">
          {{ row.material_name }}
        </BomAttributesTooltip>
      </template>
    </ElTableColumn>
    <ElTableColumn label="材质" min-width="90">
      <template #default="{ row }">{{ materialValue(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="规格" min-width="150">
      <template #default="{ row }">{{ specificationValue(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="颜色" :min-width="sewing ? 140 : 96">
      <template #default="{ row }">{{ lineColor(issue, row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="unit" label="单位" width="56" align="center" />
    <template v-if="hasPublic">
      <ElTableColumn
        v-for="column in orderColumns"
        :key="column.field"
        :label="column.label"
        :width="column.width"
        align="right"
      >
        <template #default="{ row }">{{ orderAmount(row, column.field) }}</template>
      </ElTableColumn>
    </template>
    <ElTableColumn v-if="hasDirect" label="来源" width="108">
      <template #default="{ row }">{{ isDirectLine(row) ? '裁剪车间直交' : '库存领料' }}</template>
    </ElTableColumn>
    <ElTableColumn :label="issued ? '本单出库前库存' : '公共可用库存'" :width="issued ? 120 : 108" align="right">
      <template #default="{ row }">{{ stockBefore(row) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="issued" label="出库后结余" width="96" align="right">
      <template #default="{ row }">{{ stockAfter(row) }}</template>
    </ElTableColumn>
    <template v-if="issued && hasReturns">
      <ElTableColumn label="累计已退" width="84" align="right">
        <template #default="{ row }">{{ numberText(row.returned_quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="净领数量" width="84" align="right">
        <template #default="{ row }">{{ numberText(row.net_issued_quantity) }}</template>
      </ElTableColumn>
    </template>
    <ElTableColumn label="申请数量" width="88" align="right" fixed="right">
      <template #default="{ row }">
        <strong class="font-600">{{ numberText(row.requested_quantity) }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn :label="issued ? '实际扣库' : '预计扣库'" width="88" align="right" fixed="right">
      <template #default="{ row }">{{ deduction(row) }}</template>
    </ElTableColumn>
  </ElTable>
</template>
