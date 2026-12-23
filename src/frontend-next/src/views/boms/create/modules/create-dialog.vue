<script setup lang="ts">
import { computed } from 'vue';
import { Search } from '@element-plus/icons-vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { Bom, BomProductionTaskProduct, BomWebCreationMethod } from '@/types/bom';
import { productCode, productColor, unitName } from '../task-products';
import HistoryTable from './history-table.vue';

/** 选好产品后的创建弹窗：空白新建，或复制一张历史 BOM */
const props = defineProps<{
  visible: boolean;
  product: BomProductionTaskProduct | null;
  historyKeyword: string;
  historyRows: Bom[];
  historySearching: boolean;
  historyHasMore: boolean;
  selectedHistory: { bom: Bom; label: string } | null;
  copySummary: string;
  quantityDifference: string;
  submitting: boolean;
  canSubmit: boolean;
}>();
const method = defineModel<BomWebCreationMethod>('method', { required: true });
const reason = defineModel<string>('reason', { required: true });
const emit = defineEmits<{ close: []; searchHistory: [text: string]; selectHistory: [bom: Bom]; submit: [] }>();

const facts = computed(() => {
  const { product } = props;
  if (!product) return [];
  return [
    { label: '生产任务单', value: product.task_number },
    { label: '产品名称', value: product.product_name },
    { label: '颜色', value: productColor(product) },
    { label: '产品编号', value: productCode(product) },
    { label: '生产数量', value: formatQuantity(product.order_quantity, unitName(product)) },
    { label: '计划完工', value: product.planned_end_date || product.delivery_date }
  ];
});
</script>

<template>
  <AppWindowDialog
    :model-value="visible"
    title="新建 BOM"
    :width="960"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
    :show-close="!submitting"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <div class="flex-col gap-16px" data-testid="create-dialog">
      <dl class="grid grid-cols-3 gap-x-24px gap-y-8px">
        <div v-for="fact in facts" :key="fact.label" class="min-w-0 flex gap-12px">
          <dt class="w-72px shrink-0 text-secondary">{{ fact.label }}</dt>
          <dd class="min-w-0 flex-1 break-words">{{ fact.value || '—' }}</dd>
        </div>
      </dl>

      <div class="flex-y-center flex-wrap gap-12px">
        <ElRadioGroup v-model="method" aria-label="用料来源" :disabled="submitting">
          <ElRadioButton value="BLANK">空白新建</ElRadioButton>
          <ElRadioButton value="COPY">复制历史 BOM</ElRadioButton>
        </ElRadioGroup>
        <span v-if="method === 'BLANK'" class="text-secondary">创建后在编辑页逐项添加材料</span>
        <template v-else>
          <ElInput
            :model-value="historyKeyword"
            class="w-220px!"
            aria-label="搜索历史 BOM"
            placeholder="搜索任务单号 / BOM 编号"
            :prefix-icon="Search"
            :disabled="submitting"
            clearable
            @update:model-value="emit('searchHistory', $event)"
          />
          <span v-if="historyHasMore" class="text-secondary">结果较多，可输入更完整的单号</span>
        </template>
      </div>

      <template v-if="method === 'COPY'">
        <div class="history-area">
          <HistoryTable
            :rows="historyRows"
            :loading="historySearching"
            :selected-id="selectedHistory?.bom.id"
            @select="submitting || emit('selectHistory', $event)"
          />
        </div>
        <p v-if="selectedHistory" data-testid="copy-summary">
          <strong class="font-500">已选 {{ selectedHistory.label }}。</strong>
          {{ copySummary }}
        </p>
      </template>

      <div v-if="quantityDifference">
        <p class="mb-8px text-warning">{{ quantityDifference }}</p>
        <ElInput
          v-model="reason"
          maxlength="500"
          show-word-limit
          aria-label="数量差异说明"
          aria-required="true"
          placeholder="必填，请说明数量差异及本次执行依据"
          :disabled="submitting"
        />
      </div>
    </div>
    <template #footer>
      <div class="flex justify-end gap-8px">
        <ElButton :disabled="submitting" @click="emit('close')">取消</ElButton>
        <ElButton type="primary" :loading="submitting" :disabled="!canSubmit" @click="emit('submit')">
          创建 BOM 草稿
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.history-area {
  height: clamp(180px, calc(100vh - 480px), 380px);
}
</style>
