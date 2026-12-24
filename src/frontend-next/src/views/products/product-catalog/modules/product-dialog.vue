<script setup lang="ts">
import { computed, ref } from 'vue';
import type { FormInstance } from 'element-plus';
import ProductCatalogOptionsInput from '@/components/products/ProductCatalogOptionsInput.vue';
import type { ProductCatalog } from '@/types/productCatalog';
import RecordFormDialog from '../../shared/record-form-dialog.vue';
import { listFields } from '../draft';
import { productRules, useProductForm } from '../use-product-form';

const props = defineProps<{ modelValue: boolean; product?: ProductCatalog; readonly?: boolean }>();
const emit = defineEmits<{ saved: [categoryId: string]; 'update:modelValue': [value: boolean] }>();

const formRef = ref<FormInstance>();
const state = useProductForm({ visible: () => props.modelValue, product: () => props.product }, emit, formRef);
const { form, options, editing, saving, loading, serverErrors } = state;
const { unitOptions, scaleOptions, sharedCount, namesError, suggestNames } = state;

const title = computed(() => {
  if (props.readonly) return '查看产品';
  return editing.value ? '编辑产品' : '新增产品';
});
const locked = computed(() => props.readonly || saving.value || loading.value);
</script>

<template>
  <RecordFormDialog
    :model-value="modelValue"
    :title="title"
    :width="720"
    save-text="保存"
    :readonly="readonly"
    :state="state"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <ElForm
      ref="formRef"
      class="product-form grid grid-cols-2 gap-x-16px"
      :model="form"
      :rules="productRules"
      label-position="top"
      :disabled="locked"
      @submit.prevent
    >
      <ElFormItem label="主品类" prop="category_id">
        <ElSelect v-model="form.category_id" filterable :disabled="editing || locked" placeholder="请选择主品类">
          <ElOption v-for="item in options.categories" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="品名" prop="name" :error="serverErrors.name">
        <ElInput v-if="editing" v-model="form.name" maxlength="200" />
        <ElAutocomplete
          v-else
          v-model="form.name"
          class="w-full"
          maxlength="200"
          :disabled="!form.category_id || locked"
          :placeholder="form.category_id ? '选已有的，或直接输入新品名' : '请先选择主品类'"
          :fetch-suggestions="suggestNames"
        >
          <template #default="{ item }">
            <span class="flex justify-between gap-12px">
              <span class="ellipsis-text">{{ item.value }}</span>
              <span class="text-12px text-secondary">{{ item.count }} 条</span>
            </span>
          </template>
        </ElAutocomplete>
        <p v-if="editing && !readonly && sharedCount > 1" class="text-12px text-secondary leading-20px">
          这个品名下有 {{ sharedCount }} 条产品，改名会一起改。
        </p>
        <p v-if="namesError" class="text-12px text-warning leading-20px">{{ namesError }}</p>
      </ElFormItem>
      <ElFormItem label="产品编码" prop="product_code">
        <ElInput v-model="form.product_code" maxlength="100" />
      </ElFormItem>
      <ElFormItem label="货号" prop="item_number">
        <ElInput v-model="form.item_number" maxlength="100" />
      </ElFormItem>
      <ElFormItem label="规格" prop="specification" :error="serverErrors.specification">
        <ElInput v-model="form.specification" maxlength="300" />
      </ElFormItem>
      <div class="grid grid-cols-2 gap-x-16px">
        <ElFormItem label="单位" prop="unit" :error="serverErrors.unit">
          <ElSelect v-model="form.unit" filterable clearable value-on-clear="" placeholder="请选择">
            <ElOption
              v-for="item in unitOptions"
              :key="item.value"
              :label="item.disabled ? `${item.value}（已停用）` : item.value"
              :value="item.value"
              :disabled="item.disabled"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="常规/定制" prop="scale">
          <ElSelect v-model="form.scale" clearable value-on-clear="" placeholder="未填写">
            <ElOption v-for="item in scaleOptions" :key="item" :label="item" :value="item" />
          </ElSelect>
        </ElFormItem>
      </div>
      <ElFormItem
        v-for="field in listFields"
        :key="field.key"
        class="col-span-2"
        :label="field.label"
        :prop="field.key"
        :error="serverErrors[field.key]"
      >
        <ProductCatalogOptionsInput
          v-model="form[field.key]"
          :label="field.label"
          :max-length="field.maxLength"
          :readonly="readonly"
          :disabled="locked"
        />
      </ElFormItem>
    </ElForm>
  </RecordFormDialog>
</template>

<style scoped lang="scss">
// 颜色、材质、壁厚各有一个“添加”，实心按钮会抢过下面的“保存”
.product-form :deep(.add-option:not(:disabled)) {
  border-color: transparent;
  color: var(--erp-button-primary-solid);
  background: transparent;

  &:hover {
    background: var(--erp-color-hover);
  }
}
</style>
