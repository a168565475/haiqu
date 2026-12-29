<script setup lang="ts">
import { computed } from 'vue';
import { materialAttributeText } from '@/utils/materialAttributes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { PackagingPurchaseOptions, PurchaseBatchPageDraft } from '@/types/purchaseGroup';
import type { PackagingLine } from '../../packagingPurchaseRows';
import {
  purchaseMaterialColor,
  purchaseMaterialName,
  purchaseMaterialSpecification
} from '../../purchaseMaterialDisplay';
import { extraAttributes } from '../packaging-lines';
import type { PurchaseReview } from '../use-packaging-form';

/** 提交前核对。提交结果不明时只能重试，不能关闭或返回修改 */
const review = defineModel<PurchaseReview>({ required: true });
const props = defineProps<{
  busy: boolean;
  suppliers: PackagingPurchaseOptions['suppliers'];
  savedDrafts: Array<PurchaseBatchPageDraft & { taskNumber: string }>;
}>();
const emit = defineEmits<{ close: []; submit: [] }>();

const asLine = (row: unknown) => row as PackagingLine;
const locked = computed(() => props.busy || review.value.uncertain);
const saving = computed(() => review.value.action === 'save');
const supplierNames = computed(() => new Map(props.suppliers.map(supplier => [supplier.id, supplier.supplier_name])));
const submitText = computed(() => {
  if (saving.value) return '保存草稿';
  return review.value.publishSheets ? '确认并发布' : '确认采购';
});
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="saving ? '保存供应商采购草稿' : '统一确认包材采购'"
    :width="1180"
    :min-width="288"
    :auto-max-height-ratio="0.9"
    :minimizable="false"
    :show-close="!locked"
    :close-on-click-modal="false"
    :close-on-press-escape="!locked"
    @update:model-value="value => !value && emit('close')"
  >
    <ElTable v-if="review.rows.length" :data="review.rows" row-key="purchase_group_line_id" data-testid="review-lines">
      <ElTableColumn label="生产任务单号" prop="task_number" width="128" />
      <ElTableColumn label="物料信息" min-width="180">
        <template #default="{ row }">
          <strong class="block font-500" :title="materialAttributeText(row.source.source_snapshot)">
            {{ purchaseMaterialName(row.source.source_snapshot, row.material_name) }}
          </strong>
          <span
            v-for="attribute in extraAttributes(asLine(row))"
            :key="attribute.label"
            class="block text-12px text-secondary"
          >
            {{ attribute.label }}：{{ attribute.value }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="116">
        <template #default="{ row }">{{ purchaseMaterialSpecification(row.source.source_snapshot) }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="72">
        <template #default="{ row }">{{ purchaseMaterialColor(row.source.source_snapshot) }}</template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="150">
        <template #default="{ row }">{{ supplierNames.get(row.supplier_id) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购数量" width="116" align="right">
        <template #default="{ row }">{{ row.actual_purchase_quantity }} {{ row.source.source_unit_text }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购单价" width="124" align="right">
        <template #default="{ row }">
          {{ row.whole_order ? `整单 ${review.wholeShares.get(row.purchase_group_line_id)}` : row.unit_price }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购交期" prop="delivery_date" width="112" />
    </ElTable>
    <template v-if="!saving && savedDrafts.length">
      <p class="mb-4px mt-12px text-secondary">一并确认已保存的供应商草稿：</p>
      <ul class="flex-col gap-4px">
        <li v-for="draft in savedDrafts" :key="draft.id">
          {{ draft.taskNumber }} · {{ draft.order_number }} · {{ draft.suppliers.join('、') }} ·
          {{ draft.line_count }} 项
        </li>
      </ul>
    </template>
    <p v-if="review.error" class="mt-12px text-danger" role="alert">{{ review.error }}</p>
    <template #footer>
      <div class="w-full flex-y-center gap-12px">
        <ElCheckbox v-if="!saving" v-model="review.publishSheets" :disabled="locked">确认后直接发布采购表</ElCheckbox>
        <ElButton class="ml-auto" :disabled="locked" @click="emit('close')">返回修改</ElButton>
        <ElButton class="ml-0!" type="primary" :loading="busy" @click="emit('submit')">{{ submitText }}</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
