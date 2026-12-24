<script setup lang="ts">
import { computed } from 'vue';
import type { receiptMaterialTables } from '@/utils/receiptMaterialTables';
import StatusTag from '@/components/list/status-tag.vue';
import {
  acceptedQuantityText,
  inspectByWeight,
  materialTitle,
  quantityHint,
  receivedQuantityText,
  rowStatus,
  validRow
} from '../quality-line';
import type { QualityRow } from '../quality-line';

/** 待质检明细，按材料类别分组；各类材料的属性列不同，所以用原生 table */
const props = defineProps<{
  tables: ReturnType<typeof receiptMaterialTables<QualityRow>>;
  loading: boolean;
  locked: boolean;
  emptyText: string;
}>();
const emit = defineEmits<{ select: [rows: QualityRow[], selected: boolean] }>();

const attributeWidth = (label: string) => (label === '颜色' ? 104 : 88);
const leading = [44, 48, 152, 124];
const trailing = [
  { label: '到货数量', width: 96 },
  { label: '退货数量', width: 128 },
  { label: '合格入库数量', width: 108 },
  { label: '材料仓', width: 112 },
  { label: '库区', width: 104 },
  { label: '退货/质检说明', width: 168 },
  { label: '状态', width: 88 }
];
const isQuantity = (label: string) => ['到货数量', '合格入库数量'].includes(label);

const groups = computed(() =>
  props.tables.map(table => {
    const widths = [...leading, ...table.columns.map(attributeWidth), ...trailing.map(column => column.width)];
    return { ...table, widths, width: widths.reduce((total, width) => total + width, 0) };
  })
);
const severalGroups = computed(() => groups.value.length > 1);
</script>

<template>
  <div v-loading="loading" class="quality-tables" data-testid="quality-lines">
    <section
      v-for="group in groups"
      :key="group.key"
      class="receipt-material-group"
      :data-material-category="group.key"
    >
      <h3 v-if="severalGroups || !['ALL', 'TUBE', 'OTHER'].includes(group.key)">{{ group.label }}</h3>
      <table
        class="quality-table has-select"
        :aria-label="group.label || '品质确认明细'"
        :style="{ minWidth: `${group.width}px` }"
      >
        <colgroup>
          <col v-for="(width, index) in group.widths" :key="index" :style="{ width: `${width}px` }" />
        </colgroup>
        <thead>
          <tr>
            <th class="select-cell">
              <ElCheckbox
                :model-value="group.rows.length > 0 && group.selected === group.rows.length"
                :aria-label="severalGroups ? `全选${group.label}` : '全选明细'"
                :indeterminate="group.selected > 0 && group.selected < group.rows.length"
                :disabled="locked || !group.rows.length"
                @update:model-value="
                  emit(
                    'select',
                    group.rows.map(item => item.row),
                    $event === true
                  )
                "
              />
            </th>
            <th scope="col" class="number-cell">序号</th>
            <th scope="col" class="material-cell">物料信息</th>
            <th scope="col">供应商</th>
            <th v-for="label in group.columns" :key="label" scope="col">{{ label }}</th>
            <th v-for="{ label } in trailing" :key="label" scope="col" :class="{ num: isQuantity(label) }">
              {{ label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="{ row, number, attributes } in group.rows" :key="row.line.id" :data-line-id="row.line.id">
            <td class="select-cell">
              <ElCheckbox v-model="row.included" :aria-label="`勾选第 ${number} 项`" :disabled="locked" />
            </td>
            <td class="number-cell">{{ number }}</td>
            <td class="material-cell">
              <strong class="font-500">{{ materialTitle(row.line) }}</strong>
            </td>
            <td class="supplier-cell" :title="row.line.supplier_name_snapshot">
              {{ row.line.supplier_name_snapshot || '—' }}
            </td>
            <td v-for="label in group.columns" :key="label">{{ attributes.get(label) ?? '—' }}</td>
            <td class="num quantity-cell" :title="receivedQuantityText(row.line)">
              {{ receivedQuantityText(row.line) }}
            </td>
            <td class="return-quantity-cell">
              <ElInput
                v-model="row.returnQuantity"
                class="quantity-input"
                :aria-label="`第 ${number} 项退货${inspectByWeight(row.line) ? '重量' : '数量'}`"
                inputmode="decimal"
                maxlength="19"
                :disabled="locked"
                :class="{ 'invalid-field': !validRow(row) }"
                :aria-invalid="!validRow(row)"
                :title="quantityHint(row)"
              >
                <template #suffix>{{ row.quantityInputUnit || '单位未识别' }}</template>
              </ElInput>
            </td>
            <td class="num quantity-cell font-500" :title="acceptedQuantityText(row)">
              {{ acceptedQuantityText(row) }}
            </td>
            <td>{{ row.line.warehouse_name }}</td>
            <td>{{ row.line.zone_name }}</td>
            <td class="quality-remark-cell">
              <ElInput
                v-model="row.qualityRemark"
                :aria-label="`第 ${number} 项质检说明`"
                placeholder="有退货时填写原因"
                maxlength="3000"
                :disabled="locked"
              />
            </td>
            <td><StatusTag v-bind="rowStatus(row)" /></td>
          </tr>
          <tr v-if="!group.rows.length">
            <td :colspan="group.widths.length" class="table-empty">{{ emptyText }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped lang="scss">
@use '../../receipt-tables';

.quality-tables {
  @include receipt-tables.scroll-area;
}

.quality-table {
  @include receipt-tables.grid;
}
</style>
