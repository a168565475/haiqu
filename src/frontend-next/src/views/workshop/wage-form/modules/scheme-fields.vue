<script setup lang="ts">
import { computed, nextTick, useTemplateRef, watch } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedDialog, useGuidedFields } from '@/hooks/use-guided-start';
import { injectWageForm } from '../use-wage-form';
import { orderText } from '../wage-line';
import PartVariants from './part-variants.vue';

/** 任务单、车间、工艺和工价方案；选好任务单后产品资料显示在下面一行 */
const {
  isChange,
  context,
  form,
  scheduleProduct,
  taskOptions,
  craftOptions,
  selectedCraftId,
  isMetalWorkshop,
  picksParts,
  bomItemsForCraft,
  partsPicked,
  partRequest,
  operationProductNameOptions,
  openOperationManager,
  taskProducts,
  loading,
  loadError
} = injectWageForm();

const taskSelect = useTemplateRef<SelectInstance>('taskSelect');
const workshopSelect = useTemplateRef<SelectInstance>('workshopSelect');
const craftSelect = useTemplateRef<SelectInstance>('craftSelect');
const partSelect = useTemplateRef<SelectInstance>('partSelect');
// 选完工艺后接着选部位，再弹出工序选择窗口
useGuidedFields(
  [
    { select: () => taskSelect.value, filled: () => Boolean(form.scheduleProductId) },
    { select: () => workshopSelect.value, filled: () => Boolean(form.workshopId) },
    { select: () => craftSelect.value, filled: () => Boolean(selectedCraftId.value) }
  ],
  () => !isChange.value && !loading.value && !loadError.value && Boolean(context.value)
);

const guided = useGuidedDialog();
watch(
  partRequest,
  async count => {
    if (!count || form.partIds.length) return;
    await nextTick();
    guided(() => {
      partSelect.value?.focus();
      if (!partSelect.value?.expanded) partSelect.value?.toggleMenu();
    });
  },
  { immediate: true }
);

const facts = computed(() => {
  const product = scheduleProduct.value;
  const items = [
    { label: '所属生产订单', value: product?.order_number || (product ? '—' : '选择生产任务单后自动带出') }
  ];
  if (product) {
    items.push(
      { label: '产品名称', value: product.product_name },
      { label: '产品编号', value: product.product_code || product.product_number || '—' }
    );
  }
  if (product) items.push({ label: '订单数量', value: orderText(taskProducts.value) });
  return items;
});
</script>

<template>
  <ElForm label-position="top" class="field-grid">
    <ElFormItem label="生产任务单" required>
      <ElSelect
        ref="taskSelect"
        v-model="form.scheduleProductId"
        data-testid="wage-task-select"
        aria-label="生产任务单"
        filterable
        placeholder="选择生产任务单"
        :disabled="isChange"
      >
        <ElOption
          v-for="item in taskOptions"
          :key="item.id"
          :label="`${item.task_number} · ${item.product_name}（${item.product_code || item.product_number}）`"
          :value="item.id"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="车间" required>
      <ElSelect
        ref="workshopSelect"
        v-model="form.workshopId"
        data-testid="wage-workshop-select"
        aria-label="车间"
        placeholder="选择车间"
        :disabled="isChange"
      >
        <ElOption v-for="item in context?.workshops || []" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="工艺" required>
      <ElSelect
        ref="craftSelect"
        v-model="selectedCraftId"
        data-testid="wage-craft-select"
        aria-label="工艺"
        filterable
        placeholder="选择工艺"
        :disabled="isChange"
      >
        <ElOption v-for="item in craftOptions" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="picksParts" label="部位" required>
      <ElSelect
        ref="partSelect"
        v-model="form.partIds"
        data-testid="wage-part-select"
        aria-label="部位"
        multiple
        collapse-tags
        collapse-tags-tooltip
        :max-collapse-tags="2"
        placeholder="选这次做的部位"
        no-data-text="这款没有可做的部位"
        @visible-change="$event || partsPicked()"
      >
        <ElOption
          v-for="item in bomItemsForCraft"
          :key="item.id"
          class="part-option"
          :label="item.name"
          :value="item.id"
        >
          <PartVariants
            :label="item.label"
            :variants="item.variants"
            :all-count="bomItemsForCraft.length > 3 ? taskProducts.length : 0"
          />
        </ElOption>
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="!isMetalWorkshop" label="工价方案" required>
      <ElSelect
        v-if="isChange"
        v-model="form.operationProductName"
        data-testid="operation-product-name-field"
        aria-label="工价方案"
        filterable
        placeholder="选择工价方案"
      >
        <ElOption v-for="item in operationProductNameOptions" :key="item" :label="item" :value="item" />
      </ElSelect>
      <ElButton
        v-else
        class="scheme-button"
        data-testid="choose-operation-scheme"
        aria-haspopup="dialog"
        :title="form.operationProductName"
        @click="openOperationManager"
      >
        {{ form.operationProductName || '选择或新建方案' }}
      </ElButton>
    </ElFormItem>
    <ElFormItem label="备注">
      <ElInput
        v-model="form.remark"
        type="textarea"
        aria-label="备注"
        class="scheme-remark"
        :rows="1"
        maxlength="2000"
      />
    </ElFormItem>
  </ElForm>
  <dl class="flex flex-wrap gap-x-32px gap-y-4px" data-testid="product-facts">
    <div v-for="fact in facts" :key="fact.label" class="flex gap-8px">
      <dt class="shrink-0 text-secondary">{{ fact.label }}</dt>
      <dd>{{ fact.value }}</dd>
    </div>
  </dl>
  <!-- 一款一行，颜色名字长也对得齐数量 -->
  <div v-if="taskProducts.length > 1" class="mt-4px flex gap-8px" data-testid="task-colors">
    <span class="shrink-0 text-secondary">适用款色</span>
    <ul class="min-w-0">
      <li v-for="item in taskProducts" :key="item.id" class="flex justify-between gap-24px">
        <span class="min-w-0 break-words">{{ item.color }}</span>
        <span class="shrink-0">{{ orderText([item]) }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped lang="scss">
.field-grid :deep(.el-form-item) {
  margin-bottom: 12px;
}

// 平时一行高，内容多时自动长高
.scheme-remark :deep(.el-textarea__inner) {
  min-height: 32px;
  max-height: 96px;
  field-sizing: content;
}

.scheme-button {
  width: 100%;
  justify-content: flex-start;
  font-weight: 400;

  :deep(> span) {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
