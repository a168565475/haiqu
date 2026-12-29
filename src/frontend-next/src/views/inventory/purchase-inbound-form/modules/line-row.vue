<script setup lang="ts">
import { computed, ref } from 'vue';
import { materialAttributeFields, materialSpecificationValue } from '@/utils/materialAttributes';
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PackagingPrintFiles from '@/views/procurement/PackagingPrintFiles.vue';
import { useInboundFormContext } from '../form-context';
import {
  isHardware,
  isWeightPipe,
  missingOverReceiptRemark,
  quantityHint,
  requiresOverReceiptRemark,
  validQuantity
} from '../receiving-line';
import type { ReceivingRow } from '../receiving-line';
import {
  directQuantityText,
  formatNumber,
  materialTitle,
  purchaseQuantityText,
  receivedQuantityText,
  remainingQuantityText
} from '../receiving-text';
import { isUnordered, remainingOf, supplierTotalsOf } from '../use-receiving-pick';
import SupplierSelect from './supplier-select.vue';

/** 收货明细的一行；列的条件和顺序与 receiving-columns.ts 一致 */
/** 直接改这一行的内容，不会替换整行 */
const row = defineModel<ReceivingRow>('row', { required: true });
const props = defineProps<{
  number: number;
  attributes: Map<string, string>;
  attributeLabels: string[];
  /** 正在填这一行的数量 */
  focused: boolean;
  /** 有一行正在显示重量换算，其他浮层先收起 */
  converting: boolean;
}>();
const emit = defineEmits<{ focusQuantity: [input: HTMLElement]; blurQuantity: [] }>();

const {
  isDirect,
  isSample,
  mode,
  locked,
  allRowsByRoots,
  pick,
  setIncluded,
  enterQuantity,
  setRowSupplier,
  overOrdered,
  validSupplier,
  rowWarehouses,
  warehouseZones,
  rowWarehouseChanged,
  rowPlaces,
  changeRowPlace,
  validRowWarehouse,
  validRowZone,
  readyRow
} = useInboundFormContext();

const line = computed(() => row.value.line);
/** 按任务收货选了订过货的供应商时，采购、已收、未到都只看这一家的数 */
const ordered = computed(() => (isDirect ? supplierTotalsOf(line.value, row.value.supplierId) : undefined));
const supplierGroups = computed(() => (isDirect ? pick.supplierGroups(line.value) : []));
const emptyLabel = computed(() => {
  if (ordered.value && !remainingOf(line.value, row.value.supplierId)) return '已到齐';
  return pick.unplacedHere(line.value) ? '没选位置' : '不入库';
});
const purchaseText = computed(() => {
  if (isDirect && isUnordered(line.value)) return '没下单';
  return ordered.value
    ? directQuantityText(line.value, ordered.value.purchased_quantity)
    : purchaseQuantityText(line.value, mode.value);
});
const receivedText = computed(() =>
  ordered.value
    ? directQuantityText(line.value, ordered.value.received_quantity)
    : receivedQuantityText(line.value, mode.value)
);
const over = computed(() => overOrdered(row.value));
/** 没勾的行不入库，不必标红 */
const checked = computed(() => isSample.value || Boolean(row.value.included));
const invalid = computed(() => ({
  supplier: checked.value && !validSupplier(row.value),
  quantity: checked.value && !validQuantity(row.value, mode.value),
  warehouse: checked.value && !validRowWarehouse(row.value),
  place: checked.value && !validRowZone(row.value),
  remark: missingOverReceiptRemark(row.value, mode.value)
}));
const quantityName = computed(() => (isWeightPipe(line.value) || isHardware(line.value) ? '重量' : '数量'));
const quantityUnit = computed(() => (isWeightPipe(line.value) ? 'kg' : row.value.quantityInputUnit || '单位未识别'));
/** 正在填时换算结果显示在框下方，悬停说明先收起 */
const quantityTitle = computed(() =>
  props.focused && props.converting ? undefined : quantityHint(row.value, mode.value)
);
const hovered = ref(false);
/** 计重管材按公斤收，鼠标移到这一行时给出规格和单根长度 */
const pipeNote = computed(() => {
  const { raw_bar_length_m: length } = line.value;
  if (isSample.value || !length || !isWeightPipe(line.value)) return '';
  return `${materialSpecificationValue(line.value)} · 单根长度 ${formatNumber(length)} 米`;
});
function focusQuantity(event: FocusEvent) {
  const input = event.target as HTMLInputElement;
  emit('focusQuantity', input.closest<HTMLElement>('.quantity-input') ?? input);
}
</script>

<template>
  <tr :data-row-id="line.id" :class="{ 'is-off': !checked }" @mouseenter="hovered = true" @mouseleave="hovered = false">
    <td class="select-cell">
      <ElCheckbox
        :model-value="checked"
        :aria-label="`勾选第 ${number} 项`"
        :disabled="locked || isSample"
        @update:model-value="setIncluded(row, $event === true)"
      />
    </td>
    <td class="number-cell">{{ number }}</td>
    <td class="material-cell">
      <ElTooltip v-if="pipeNote" placement="top" :show-after="80" :visible="hovered && !converting" :content="pipeNote">
        <strong class="font-500">{{ materialTitle(line) }}</strong>
      </ElTooltip>
      <strong v-else class="font-500">{{ materialTitle(line) }}</strong>
      <PackagingPrintFiles v-if="line.print_files?.length" receiving :files="line.print_files" />
    </td>
    <td v-if="isSample">
      <BomAttributesTooltip :fields="materialAttributeFields(line)">
        {{ materialSpecificationValue(line) }}
      </BomAttributesTooltip>
    </td>
    <td v-if="isDirect" class="supplier-cell">
      <SupplierSelect
        :model-value="row.supplierId"
        :groups="supplierGroups"
        :aria-label="`第 ${number} 项供应商`"
        placeholder="选择供应商"
        :disabled="locked"
        :class="{ 'invalid-field': invalid.supplier }"
        :aria-invalid="invalid.supplier"
        @update:model-value="setRowSupplier(row, $event)"
      />
    </td>
    <td v-else class="supplier-cell" :title="line.supplier_name">{{ line.supplier_name || '—' }}</td>
    <template v-if="!isSample">
      <td v-for="label in attributeLabels" :key="label">{{ attributes.get(label) ?? '—' }}</td>
    </template>
    <td v-if="isDirect" class="num purchase-quantity-cell">
      {{ directQuantityText(line, line.demand_quantity) }}
    </td>
    <td class="num purchase-quantity-cell" :title="purchaseText">{{ purchaseText }}</td>
    <td class="num">
      {{ receivedText }}
      <small v-if="line.receipt_quantity_mode === 'ROOTS' && !allRowsByRoots" class="block text-12px text-secondary">
        合格及待检
      </small>
    </td>
    <td v-if="!isSample && !isDirect" class="num purchase-quantity-cell">{{ remainingQuantityText(line) }}</td>
    <td v-if="isSample" class="num" data-testid="sample-receiving-quantity">{{ remainingQuantityText(line) }}</td>
    <td v-else>
      <ElInput
        :model-value="row.receivedQuantity"
        class="quantity-input"
        :aria-label="`第 ${number} 项到货${quantityName}`"
        inputmode="decimal"
        maxlength="19"
        :disabled="locked"
        :class="{ 'invalid-field': invalid.quantity }"
        :aria-invalid="invalid.quantity"
        :title="quantityTitle"
        @update:model-value="enterQuantity(row, $event)"
        @focus="focusQuantity"
        @blur="emit('blurQuantity')"
      >
        <template #suffix>{{ quantityUnit }}</template>
      </ElInput>
    </td>
    <td v-if="isDirect">
      <ElSelect
        :model-value="validRowZone(row) ? row.zoneId : ''"
        :aria-label="`第 ${number} 项存放位置`"
        placeholder="选择位置"
        filterable
        :disabled="locked"
        :class="{ 'invalid-field': invalid.place }"
        :aria-invalid="invalid.place"
        @update:model-value="changeRowPlace(row, $event)"
      >
        <ElOption v-for="item in rowPlaces(line)" :key="item.zoneId" :label="item.label" :value="item.zoneId" />
      </ElSelect>
    </td>
    <td v-if="!isDirect">
      <ElSelect
        v-model="row.warehouseId"
        :aria-label="`第 ${number} 项材料仓`"
        placeholder="选择仓库"
        :disabled="locked"
        :class="{ 'invalid-field': invalid.warehouse }"
        :aria-invalid="invalid.warehouse"
        @change="rowWarehouseChanged(row)"
      >
        <ElOption v-for="item in rowWarehouses(line)" :key="item.id" :label="item.warehouse_name" :value="item.id" />
      </ElSelect>
    </td>
    <td v-if="!isDirect">
      <ElSelect
        v-model="row.zoneId"
        :aria-label="`第 ${number} 项库区`"
        placeholder="选择库区"
        :disabled="locked || !row.warehouseId"
      >
        <ElOption
          v-for="item in warehouseZones(row.warehouseId)"
          :key="item.id"
          :label="item.zone_name"
          :value="item.id"
        />
      </ElSelect>
    </td>
    <td class="remark-cell">
      <ElInput
        v-model="row.remark"
        :aria-label="`第 ${number} 项${isDirect ? '备注' : '差异说明'}`"
        :maxlength="3000"
        :disabled="locked"
        :aria-required="requiresOverReceiptRemark(row, mode)"
        :aria-invalid="invalid.remark"
        :class="{ 'invalid-field': invalid.remark }"
      />
      <small v-if="invalid.remark" class="over-receipt-hint">超出待收量，备注必填</small>
    </td>
    <td>
      <span v-if="!checked" class="text-secondary">{{ emptyLabel }}</span>
      <StatusTag v-else-if="!readyRow(row)" tone="waiting" label="待完善" />
      <ElTooltip v-else-if="over" placement="top" :content="`比订单多 ${over}，多的记成没下采购单的到货`">
        <StatusTag tone="active" label="多收" />
      </ElTooltip>
      <StatusTag v-else tone="done" label="已完善" />
    </td>
  </tr>
</template>
