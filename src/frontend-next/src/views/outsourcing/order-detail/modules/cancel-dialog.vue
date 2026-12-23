<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import { useOrderDetailContext } from '../detail-context';
import { numberText } from '../order-text';

/** 取消委外总单前的确认 */
const {
  detail,
  dialog,
  cancellationRemark,
  pending,
  saving,
  canCancel,
  stateLabel,
  sourceLabel,
  quantityUnit,
  submitCancel
} = useOrderDetailContext();

const quantityText = computed(() => {
  const order = detail.value;
  const lineCount = order?.lines.length ?? 0;
  const internalCount = order?.internal_sewing_parts?.length;
  if (internalCount) return `本厂 ${internalCount} 个部位，外厂 ${lineCount} 个部位`;
  return `${numberText(order?.total_quantity)} ${quantityUnit.value} · ${lineCount} 个部位`;
});
const facts = computed(() => {
  const orderNumber = { label: '外发单号', value: detail.value?.order_number };
  if (detail.value?.sewing_group_id) return [orderNumber];
  return [
    orderNumber,
    { label: '当前状态', value: stateLabel.value },
    { label: '材料来源', value: sourceLabel.value },
    { label: '原单数量', value: quantityText.value }
  ];
});

function closeDialog(value: boolean) {
  if (!value && !saving.value) dialog.value = '';
}
function beforeClose(done: () => void) {
  if (!saving.value) done();
}
</script>

<template>
  <AppWindowDialog
    :model-value="dialog === 'cancel'"
    title="取消委外总单"
    :width="560"
    :before-close="beforeClose"
    :close-on-click-modal="!saving"
    :close-on-press-escape="!saving"
    @update:model-value="closeDialog"
  >
    <div class="cancel-confirm flex-col gap-12px">
      <FactList :facts="facts" />
      <table v-if="detail?.sewing_group_id" class="cancel-products" aria-label="本次取消的产品">
        <thead>
          <tr>
            <th scope="col">本次取消的产品</th>
            <th scope="col">颜色</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="product in detail.sewing_products" :key="product.id">
            <td>{{ product.product_name }}</td>
            <td>{{ product.product_color_display || '颜色未填' }}</td>
          </tr>
        </tbody>
      </table>
      <p>确认后取消未发生收发的委外总单，原记录保留；仓库库存不发生变化。</p>
      <label class="flex-col gap-4px">
        <span class="text-secondary">取消备注（选填）</span>
        <ElInput
          v-model="cancellationRemark"
          :disabled="saving || Boolean(pending)"
          type="textarea"
          :rows="3"
          maxlength="2000"
          resize="none"
          placeholder="填写取消原因或调整说明"
          aria-label="取消备注"
        />
      </label>
      <p class="text-secondary">需要调整加工厂时，取消后重新创建委外总单。</p>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="dialog = ''">保留原单</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!canCancel" @click="submitCancel">确认取消</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.cancel-products {
  width: 100%;
  border-collapse: collapse;

  th,
  td {
    height: 36px;
    padding: 0 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    text-align: left;
  }

  th {
    color: var(--erp-table-header-text);
    background: var(--erp-table-header-fill);
    font-weight: 500;
  }
}
</style>
