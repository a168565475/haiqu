<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { returnSections } from '@/types/materialReturn';
import type { ReturnSource } from '@/types/materialReturn';

/** 退料明细的公共列，登记、选料和记录详情共用；整列都没有内容时不显示 */
const props = defineProps<{
  rows: ReturnSource[];
  /** 显示原出库、已退、可退 */
  quantities?: boolean;
  showSection?: boolean;
}>();
defineSlots<{ 'receiving-zone'?: (scope: { row: ReturnSource }) => unknown }>();

const hasNumber = computed(() => props.rows.some(row => row.material_number));
const showProcessing = computed(() => props.rows.some(row => row.line_type === 'SEMI'));
/** 未审核的领料按实收登记，需要选收货库区 */
const hasRegistration = computed(() => props.rows.some(row => row.source_kind === 'REGISTER'));

const sectionName = (row: ReturnSource) => returnSections[row.section_code];
const place = (row: ReturnSource) => [row.warehouse_name, row.zone_name].filter(Boolean).join(' / ') || '—';
const receivedPlace = (row: ReturnSource) =>
  row.zone_name ? `${place(row)}${row.batch_label ? ` · ${row.batch_label}` : ''}` : '—';
const available = (row: ReturnSource) =>
  row.source_kind === 'REGISTER' && row.available_quantity === null ? '按实收' : compactDecimal(row.available_quantity);
</script>

<template>
  <ElTableColumn v-if="showSection" label="分区" width="76">
    <template #default="{ row }">{{ sectionName(row) }}</template>
  </ElTableColumn>
  <ElTableColumn label="品名" min-width="132" show-overflow-tooltip>
    <template #default="{ row }">
      <strong class="font-500">{{ row.material_name }}</strong>
      <div v-if="hasNumber && row.material_number" class="ellipsis-text text-12px text-secondary">
        {{ row.material_number }}
      </div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="部位" min-width="92" show-overflow-tooltip>
    <template #default="{ row }">{{ row.part_name || '—' }}</template>
  </ElTableColumn>
  <ElTableColumn label="规格" min-width="120" show-overflow-tooltip>
    <template #default="{ row }">{{ row.specification || '—' }}</template>
  </ElTableColumn>
  <ElTableColumn label="颜色" min-width="76" show-overflow-tooltip>
    <template #default="{ row }">{{ row.color || '—' }}</template>
  </ElTableColumn>
  <ElTableColumn v-if="showProcessing" label="加工状态" min-width="88" show-overflow-tooltip>
    <template #default="{ row }">{{ row.processing_status || '—' }}</template>
  </ElTableColumn>
  <ElTableColumn prop="unit" label="单位" width="58" />
  <template v-if="quantities">
    <ElTableColumn label="原出库" min-width="80" align="right">
      <template #default="{ row }">{{ compactDecimal(row.issued_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn label="已退" min-width="72" align="right">
      <template #default="{ row }">{{ compactDecimal(row.returned_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn label="可退" min-width="76" align="right">
      <template #default="{ row }">{{ available(row) }}</template>
    </ElTableColumn>
  </template>
  <ElTableColumn
    :label="hasRegistration ? '收货仓库 / 库区' : '原仓库 / 库区'"
    min-width="184"
    :show-overflow-tooltip="!hasRegistration"
  >
    <template #default="{ row }">
      <slot v-if="row.source_kind === 'REGISTER'" name="receiving-zone" :row="row">{{ receivedPlace(row) }}</slot>
      <template v-else>{{ row.warehouse_name }} / {{ row.zone_name }}</template>
    </template>
  </ElTableColumn>
  <ElTableColumn label="原领料单号" min-width="150">
    <template #default="{ row }">
      <ElTooltip v-if="row.source_issue_numbers?.length" :content="row.source_issue_numbers.join('、')" placement="top">
        <span>{{ row.issue_number }}</span>
      </ElTooltip>
      <template v-else>{{ row.issue_number }}</template>
    </template>
  </ElTableColumn>
  <ElTableColumn prop="workshop_name" label="领料车间" min-width="96" show-overflow-tooltip />
  <ElTableColumn label="领料归属" min-width="116" show-overflow-tooltip>
    <template #default="{ row }">
      {{ row.issue_scope === 'TASK_PACKAGING' ? '整单包材' : row.product_name || '—' }}
    </template>
  </ElTableColumn>
</template>
