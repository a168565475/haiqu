<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import MetalReceiptTable from '@/components/inventory/MetalReceiptTable.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import { capacity, format, missingReason } from '../metal-receipt-view';
import type { ReceiptRow } from '../metal-receipt-view';

/** 说明“可入库”是怎么算出来的：必需工序、三项取小、减去已占用 */
const props = defineProps<{ modelValue: boolean; row: ReceiptRow | null; wholeTask: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>();

const columns = [
  { key: 'name', label: '必需工序', width: 250 },
  { key: 'quantity', label: '有效累计报工（支）', width: 200, num: true },
  { key: 'basis', label: '完成依据', width: 200 }
];
const processing = computed(() => props.row?.metal_processing);
const join = (values: string[]) => [...new Set(values)].join('；');
const facts = computed(() => {
  const schemes = processing.value?.schemes || [];
  return [
    { label: '已批准方案', value: schemes.map(scheme => `${scheme.scheme_number} · V${scheme.version}`).join('；') },
    { label: '生效日期', value: join(schemes.map(scheme => scheme.effective_from)) },
    { label: '核算截至', value: processing.value?.as_of }
  ];
});
const limits = computed(() => {
  const { row } = props;
  if (!row) return [];
  return [
    [
      { label: '订单净需求', value: row.required },
      { label: '实领投入', value: row.issued },
      { label: '最低报工', value: row.metal_processing.reported_minimum },
      { label: '三项取小 · 首次产出上限', value: row.metal_processing.first_output_limit }
    ],
    [
      { label: '减：已首次入库', value: row.received },
      { label: '减：已直接发出', value: row.sent },
      { label: '减：有效待发预留', value: row.reserved },
      { label: '本次最多可入', value: capacity(row) }
    ]
  ];
});
const isMinimum = (quantity: string) => Number(quantity) === Number(processing.value?.reported_minimum);
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    :title="`${row?.part || ''} · 加工完成依据`"
    :width="860"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="row && processing" class="d1-basis semi-receipt-dialog flex-col gap-12px">
      <ElAlert v-if="!processing.basis_ready" type="warning" :closable="false" show-icon :title="missingReason(row)" />
      <template v-else>
        <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="facts" />
        <MetalReceiptTable :columns="columns" :rows="processing.operations" row-key="operation_id">
          <template #cell-quantity="{ row: operation }">{{ format(operation.quantity) }}</template>
          <template #cell-basis="{ row: operation }">
            <StatusTag
              v-if="isMinimum(operation.quantity)"
              tone="waiting"
              :label="Number(operation.quantity) === 0 ? '尚未报工 · 最低值' : '最低值'"
            />
            <span v-else class="muted">已累计</span>
          </template>
        </MetalReceiptTable>
        <p class="muted">
          {{
            wholeTask
              ? '同一任务的共用工序只累计一次，各款专属工序按原款核对。'
              : '按本生产任务产品的同一部位、同一工序，累计不同人员和日期的有效报工。'
          }}
        </p>
        <dl
          v-for="(group, index) in limits"
          :key="index"
          class="grid grid-cols-4 gap-16px border-1 border-line rounded-6px border-solid px-16px py-12px"
        >
          <div v-for="limit in group" :key="limit.label" class="flex-col gap-4px">
            <dt class="text-secondary">{{ limit.label }}</dt>
            <dd class="text-18px font-600 tabular-nums">
              {{ format(limit.value) }}
              <small class="text-12px text-secondary font-400">支</small>
            </dd>
          </div>
        </dl>
        <ElAlert
          v-if="processing.future_blockers.length"
          type="warning"
          :closable="false"
          show-icon
          :title="processing.future_blockers.join('；')"
        />
        <p class="muted">入库与加工件直接外发共用该部位额度；半成品后续领走或外发，不恢复首次产出额度。</p>
      </template>
    </div>
    <template #footer>
      <ElButton type="primary" @click="emit('update:modelValue', false)">我知道了</ElButton>
    </template>
  </AppWindowDialog>
</template>
