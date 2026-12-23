<script setup lang="ts">
import { ref } from 'vue';
import type { FormInstance } from 'element-plus';
import RecordFormDialog from '../../shared/record-form-dialog.vue';
import { LEGACY_COLOR_VALUE, materialRules, useMaterialForm, warehouseKey } from '../use-material-form';

const props = defineProps<{ modelValue: boolean; recordId?: string }>();
const emit = defineEmits<{ saved: []; 'update:modelValue': [value: boolean] }>();

const formRef = ref<FormInstance>();
const state = useMaterialForm({ visible: () => props.modelValue, recordId: () => props.recordId }, emit, formRef);
const { form, options, editing, saving, loading, serverErrors, warehouseError, isPackagingCategory } = state;
const { categoryOptions, unitOptions, colorOptions, warehouses, changeItemType, changeCategory } = state;
</script>

<template>
  <RecordFormDialog
    :model-value="modelValue"
    :title="editing ? '编辑原料' : '新增原料'"
    :save-text="editing ? '保存修改' : '保存原料'"
    :state="state"
    :save-disabled="!warehouses.length"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <ElForm
      ref="formRef"
      class="grid grid-cols-4 gap-x-16px"
      :model="form"
      :rules="materialRules"
      label-position="top"
      :disabled="saving || loading"
      @submit.prevent
    >
      <ElFormItem label="类型" prop="item_type" :error="serverErrors.item_type">
        <ElSelect :model-value="form.item_type" placeholder="请选择类型" @update:model-value="changeItemType">
          <ElOption v-for="item in options.item_types" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="类别" prop="category" :error="serverErrors.category">
        <ElSelect
          :model-value="form.category"
          filterable
          :disabled="!form.item_type"
          :placeholder="form.item_type ? '请选择类别' : '请先选择类型'"
          @update:model-value="changeCategory"
        >
          <ElOption v-for="item in categoryOptions" :key="item.id" :label="item.category_name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="品名" prop="material_name" :error="serverErrors.material_name">
        <ElInput v-model="form.material_name" maxlength="200" placeholder="请输入品名" />
      </ElFormItem>
      <ElFormItem label="颜色" prop="color" :error="serverErrors.color">
        <ElSelect v-model="form.color" clearable filterable placeholder="请选择颜色">
          <ElOption
            v-if="form.color === LEGACY_COLOR_VALUE"
            :label="form.legacy_color === '/' ? '历史值：无颜色（/）' : `历史值：${form.legacy_color}`"
            :value="LEGACY_COLOR_VALUE"
          />
          <ElOption v-for="item in colorOptions" :key="item.id" :label="item.label" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="规格" prop="specification" :error="serverErrors.specification">
        <ElInput v-model="form.specification" maxlength="300" placeholder="请输入规格" />
      </ElFormItem>
      <ElFormItem label="材质" prop="material" :error="serverErrors.material">
        <ElInput v-model="form.material" maxlength="200" placeholder="请输入材质" />
      </ElFormItem>
      <ElFormItem label="单位" prop="unit" :error="serverErrors.unit">
        <ElSelect v-model="form.unit" filterable placeholder="请选择单位">
          <ElOption v-for="item in unitOptions" :key="item.id" :label="item.unit_name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="仓库名称" prop="warehouse_key" :error="warehouseError">
        <ElSelect v-model="form.warehouse_key" filterable :disabled="!warehouses.length" placeholder="请选择仓库名称">
          <ElOption
            v-for="item in warehouses"
            :key="warehouseKey(item)"
            :label="item.warehouse_name"
            :value="warehouseKey(item)"
          />
        </ElSelect>
        <span v-if="!warehouses.length" class="text-12px text-warning">当前没有有效仓库组合，不能保存。</span>
      </ElFormItem>
      <template v-if="isPackagingCategory">
        <ElFormItem label="是否包材辅料" prop="is_packaging_auxiliary" :error="serverErrors.is_packaging_auxiliary">
          <ElRadioGroup v-model="form.is_packaging_auxiliary">
            <ElRadio :value="true">是</ElRadio>
            <ElRadio :value="false">否</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
        <ElFormItem label="箱子形状" prop="box_shape" :error="serverErrors.box_shape">
          <ElSelect v-model="form.box_shape" clearable placeholder="请选择箱子形状">
            <ElOption v-for="item in options.box_shapes" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
      </template>
      <ElFormItem class="col-span-4" label="备注" prop="notes" :error="serverErrors.notes">
        <ElInput v-model="form.notes" type="textarea" :rows="3" placeholder="请填写备注" />
      </ElFormItem>
    </ElForm>
  </RecordFormDialog>
</template>
