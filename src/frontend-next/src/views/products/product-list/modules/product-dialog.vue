<script setup lang="ts">
import { ref } from 'vue';
import type { FormInstance } from 'element-plus';
import RecordFormDialog from '../../shared/record-form-dialog.vue';
import { productRules, useProductForm } from '../use-product-form';

const props = defineProps<{ modelValue: boolean; recordId?: string }>();
const emit = defineEmits<{ saved: []; 'update:modelValue': [value: boolean] }>();

const formRef = ref<FormInstance>();
const state = useProductForm({ visible: () => props.modelValue, recordId: () => props.recordId }, emit, formRef);
const { form, editing, saving, loading, serverErrors } = state;
const { categoryOptions, unitOptions, productItemOptions, relationMismatch, changeCategory } = state;
</script>

<template>
  <RecordFormDialog
    :model-value="modelValue"
    :title="editing ? '编辑产品' : '新增产品'"
    :save-text="editing ? '保存修改' : '保存产品'"
    :state="state"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <ElAlert
      v-if="relationMismatch"
      title="当前历史类别与货号不匹配；两个关联均不修改时可保留，主动修改后必须重新匹配。"
      type="warning"
      :closable="false"
      show-icon
    />
    <ElForm
      ref="formRef"
      class="grid grid-cols-4 gap-x-16px"
      :model="form"
      :rules="productRules"
      label-position="top"
      :disabled="saving || loading"
      @submit.prevent
    >
      <ElFormItem label="品号" prop="product_number" :error="serverErrors.product_number">
        <ElInput v-model="form.product_number" maxlength="100" placeholder="请输入唯一品号" />
      </ElFormItem>
      <ElFormItem label="类型"><ElInput model-value="成品" disabled /></ElFormItem>
      <ElFormItem label="产品编码" prop="product_code" :error="serverErrors.product_code">
        <ElInput v-model="form.product_code" maxlength="100" placeholder="可不填，填写后须唯一" />
      </ElFormItem>
      <ElFormItem label="品名" prop="product_name" :error="serverErrors.product_name">
        <ElInput v-model="form.product_name" maxlength="200" placeholder="请输入品名" />
      </ElFormItem>
      <ElFormItem label="类别" prop="category" :error="serverErrors.category">
        <ElSelect
          :model-value="form.category"
          filterable
          placeholder="请选择成品类别"
          @update:model-value="changeCategory"
        >
          <ElOption v-for="item in categoryOptions" :key="item.id" :label="item.category_name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="货号" prop="product_item" :error="serverErrors.product_item">
        <ElSelect
          v-model="form.product_item"
          filterable
          :disabled="!form.category"
          :placeholder="form.category ? '请选择货号' : '请先选择类别'"
        >
          <ElOption v-for="item in productItemOptions" :key="item.id" :label="item.item_number" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="规格" prop="specification" :error="serverErrors.specification">
        <ElInput v-model="form.specification" maxlength="300" placeholder="请输入规格" />
      </ElFormItem>
      <ElFormItem label="单位" prop="unit" :error="serverErrors.unit">
        <ElSelect v-model="form.unit" filterable placeholder="请选择单位">
          <ElOption v-for="item in unitOptions" :key="item.id" :label="item.unit_name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="仓库名称" prop="warehouse_name" :error="serverErrors.warehouse_name">
        <ElInput v-model="form.warehouse_name" maxlength="150" placeholder="请输入仓库名称" />
      </ElFormItem>
      <ElFormItem label="规模" prop="scale" :error="serverErrors.scale">
        <ElSelect v-model="form.scale">
          <ElOption label="定制" value="CUSTOM" />
          <ElOption label="常规" value="REGULAR" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="状态" prop="status" :error="serverErrors.status">
        <ElSelect v-model="form.status">
          <ElOption label="正常" value="ACTIVE" />
          <ElOption label="废弃" value="INACTIVE" />
        </ElSelect>
      </ElFormItem>
    </ElForm>
  </RecordFormDialog>
</template>
