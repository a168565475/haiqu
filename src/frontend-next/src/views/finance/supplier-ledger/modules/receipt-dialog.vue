<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { fetchMaterialReceipts } from '@/api/inventory';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { MaterialInbound } from '@/types/inventory';
import FactGrid from '../../shared/fact-grid.vue';

/** 从往来明细查看入库单。按根收货的管材显示根数，与仓库一致 */
const props = defineProps<{ inboundId: string }>();
const emit = defineEmits<{ close: [] }>();

type ReceiptLine = MaterialInbound['lines'][number];
type QuantityKind = 'received' | 'return' | 'accepted';

const receipt = ref<MaterialInbound>();
const error = ref('');
const loading = ref(false);
const quantityColumns: Array<{ key: QuantityKind; label: string }> = [
  { key: 'received', label: '收货数量' },
  { key: 'return', label: '退货数量' },
  { key: 'accepted', label: '合格数量' }
];
const byRoots = (line: ReceiptLine) => line.calculation_snapshot?.receipt_quantity_mode === 'ROOTS';
const quantityText = (line: ReceiptLine, kind: QuantityKind) =>
  byRoots(line) ? line[`${kind}_bar_count`] : line[`${kind}_quantity`];
const hasWeight = computed(() => receipt.value?.lines.some(line => !byRoots(line)));
const facts = computed(() => {
  const value = receipt.value;
  if (!value) return [];
  return [
    { label: '入库日期', value: value.inbound_date },
    { label: '采购单号', value: value.purchase_order_number },
    { label: '收货人', value: value.received_by_name },
    { label: '品质确认人', value: value.quality_confirmed_by_name },
    { label: '状态', value: value.status_display }
  ];
});

async function readReceipt() {
  error.value = '';
  loading.value = true;
  try {
    const [record] = await fetchMaterialReceipts({ inbound_id: props.inboundId });
    receipt.value = record;
    if (!record) error.value = '该入库单不存在或不在可查看范围内。';
  } catch {
    error.value = '入库单加载失败，请重试。';
  } finally {
    loading.value = false;
  }
}

onMounted(readReceipt);
</script>

<template>
  <AppWindowDialog
    model-value
    :title="receipt?.inbound_number ?? '入库单'"
    :width="1040"
    :min-width="290"
    :minimizable="false"
    @update:model-value="emit('close')"
  >
    <section v-loading="loading" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false">
        <ElButton link type="primary" @click="readReceipt">重试</ElButton>
      </ElAlert>
      <template v-if="receipt">
        <FactGrid :facts="facts" />
        <ElTable :data="receipt.lines" row-key="id" max-height="400" aria-label="入库明细">
          <ElTableColumn prop="material_snapshot" label="材料名称" min-width="144" show-overflow-tooltip />
          <ElTableColumn prop="specification_snapshot" label="规格" min-width="152" show-overflow-tooltip />
          <ElTableColumn
            v-for="column in quantityColumns"
            :key="column.key"
            :label="column.label"
            width="100"
            align="right"
          >
            <template #default="{ row }">{{ quantityText(row, column.key) }}</template>
          </ElTableColumn>
          <ElTableColumn label="单位" width="84">
            <template #default="{ row }">{{ byRoots(row) ? '根' : row.source_unit_text_snapshot }}</template>
          </ElTableColumn>
          <ElTableColumn v-if="hasWeight" label="合格实重（KG）" width="132" align="right">
            <template #default="{ row }">{{ row.accepted_weight_kg ?? '—' }}</template>
          </ElTableColumn>
        </ElTable>
      </template>
    </section>
    <template #footer><ElButton @click="emit('close')">关闭</ElButton></template>
  </AppWindowDialog>
</template>
