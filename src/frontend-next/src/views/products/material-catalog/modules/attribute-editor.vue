<script setup lang="ts">
import { computed } from 'vue';
import MaterialAttributeOptions from '@/components/products/MaterialAttributeOptions.vue';
import MaterialColorOptions from '@/components/products/MaterialColorOptions.vue';
import type { CatalogDetail } from '../use-catalog-detail';
import type { CatalogOptions } from '../use-catalog-options';
import ShapeOptions from './shape-options.vue';
import WarehouseField from './warehouse-field.vue';

const { detail, options } = defineProps<{ detail: CatalogDetail; options: CatalogOptions }>();
const { catalog, template, definitions, canEdit, editingDisabled, editorGeneration, setEditor } = detail;
const { baseFields, colorOptions, unitOptions, warehouseOptions, optionItems } = options;
const { saveOption, updateOption, removeOption, saveColorOption, updateColorOption } = options;

// 委外布面本身就是半成品，只存半成品仓库
const warehouseField = computed(() =>
  catalog.value?.category_key === 'FABRIC_SEMI' ? 'semi_warehouse_id' : 'base_warehouse_id'
);
const sprayTitle = computed(() => (catalog.value?.category_key === 'TUBE' ? '半成品属性' : '喷塑属性'));
</script>

<template>
  <template v-if="catalog && template">
    <section :key="`${catalog.id}:${editorGeneration}`" class="px-20px py-12px" aria-label="品名属性">
      <WarehouseField
        v-model="catalog[warehouseField]"
        :label="warehouseField === 'semi_warehouse_id' ? '半成品仓库' : '原料仓库'"
        :options="warehouseOptions"
        :disabled="!canEdit || editingDisabled"
      />
      <template v-for="field in baseFields" :key="field.key">
        <ShapeOptions v-if="field.kind === 'shape'" :field="field" :detail="detail" :options="options" />
        <MaterialColorOptions
          v-else-if="field.key === 'color' && catalog.category_key === 'FABRIC'"
          :ref="instance => setEditor(`BASE:${field.key}`, instance as any)"
          :label="field.label"
          :options="colorOptions"
          :readonly="!canEdit"
          :disabled="editingDisabled"
          :on-save="saveColorOption"
          :on-update="updateColorOption"
          :on-remove="id => removeOption(field, id)"
        />
        <MaterialAttributeOptions
          v-else
          :ref="instance => setEditor(`BASE:${field.key}`, instance as any)"
          :label="field.label"
          :field-key="field.key"
          :kind="field.kind"
          scope="BASE"
          :options="optionItems({ field, scope: 'BASE' })"
          :available-units="unitOptions"
          :readonly="!canEdit"
          :disabled="editingDisabled"
          :on-save="value => saveOption({ field, scope: 'BASE' }, value)"
          :on-update="(id, value) => updateOption(field, id, value)"
          :on-remove="id => removeOption(field, id)"
        />
      </template>
    </section>
    <section
      v-if="template.supports_spray"
      :key="`${catalog.id}:${editorGeneration}:spray`"
      class="mx-20px border-t-1 border-line border-solid py-12px"
      :aria-label="sprayTitle"
    >
      <div class="flex-y-center gap-16px pb-8px">
        <h2 class="text-15px font-600">{{ sprayTitle }}</h2>
        <ElCheckbox v-model="catalog.spray_enabled" data-testid="spray-enabled" :disabled="!canEdit || editingDisabled">
          喷塑
        </ElCheckbox>
      </div>
      <WarehouseField
        v-model="catalog.semi_warehouse_id"
        label="半成品仓库"
        :options="warehouseOptions"
        :disabled="!canEdit || editingDisabled"
      />
      <div v-show="catalog.spray_enabled">
        <MaterialAttributeOptions
          v-for="field in definitions?.spray_fields"
          :key="field.key"
          :ref="instance => setEditor(`SPRAY:${field.key}`, instance as any)"
          :label="field.label"
          :field-key="field.key"
          :kind="field.kind"
          scope="SPRAY"
          :options="optionItems({ field, scope: 'SPRAY' })"
          :available-units="unitOptions"
          :readonly="!canEdit"
          :disabled="editingDisabled"
          :on-save="value => saveOption({ field, scope: 'SPRAY' }, value)"
          :on-update="(id, value) => updateOption(field, id, value)"
          :on-remove="id => removeOption(field, id)"
        />
      </div>
    </section>
  </template>
</template>
