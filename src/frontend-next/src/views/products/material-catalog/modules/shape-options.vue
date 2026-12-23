<script setup lang="ts">
import { Delete } from '@element-plus/icons-vue';
import MaterialAttributeOptions from '@/components/products/MaterialAttributeOptions.vue';
import type { MaterialFieldDefinition } from '@/types/materialCatalog';
import type { CatalogDetail } from '../use-catalog-detail';
import type { CatalogOptions } from '../use-catalog-options';

/** 截面形状：每个形状一行，后面维护它自己的尺寸 */
const { detail, options } = defineProps<{
  field: MaterialFieldDefinition;
  detail: CatalogDetail;
  options: CatalogOptions;
}>();
const { canEdit, editingDisabled, setEditor } = detail;
const { shapes, dimensionFields, optionItems, saveOption, updateOption, removeOption } = options;
</script>

<template>
  <div class="shape-group">
    <div class="flex gap-12px pb-4px text-12px text-secondary">
      <span class="w-120px flex-none">{{ field.label }}</span>
      <span v-for="dimension in dimensionFields" :key="dimension.key">{{ dimension.label }}</span>
    </div>
    <template v-for="dimension in dimensionFields" :key="dimension.key">
      <MaterialAttributeOptions
        v-for="shape in shapes"
        :key="shape.id"
        :ref="instance => setEditor(`BASE:${dimension.key}:${shape.id}`, instance as any)"
        :label="shape.value"
        :field-key="dimension.key"
        :kind="dimension.kind"
        scope="BASE"
        :parent-id="shape.id"
        :options="optionItems({ field: dimension, scope: 'BASE', parentId: shape.id })"
        :parent-options="shapes.map(item => item.value)"
        :readonly="!canEdit"
        :disabled="editingDisabled"
        :on-save="value => saveOption({ field: dimension, scope: 'BASE', parentId: shape.id }, value)"
        :on-update="(id, value) => updateOption(dimension, id, value)"
        :on-remove="id => removeOption(dimension, id)"
      >
        <template #label="{ remove, edit, busy, pending }">
          <span class="shape-label">
            <button
              v-if="canEdit"
              type="button"
              class="text-left"
              data-action="edit"
              :aria-label="`修改${shape.value}`"
              :disabled="editingDisabled || busy"
              @click="edit({ id: shape.id, label: shape.value }, field.label)"
            >
              {{ shape.value }}
            </button>
            <span v-else>{{ shape.value }}</span>
            <button
              v-if="canEdit"
              type="button"
              class="shape-delete"
              data-action="delete"
              :aria-label="`删除${shape.value}`"
              :title="`删除${shape.value}`"
              :disabled="editingDisabled || busy || pending"
              @click.stop="remove(shape.id)"
            >
              <Delete aria-hidden="true" />
            </button>
          </span>
        </template>
      </MaterialAttributeOptions>
      <p v-if="!shapes.length" class="py-4px text-secondary">
        先添加{{ field.label }}，再维护对应{{ dimension.label }}。
      </p>
    </template>
    <MaterialAttributeOptions
      v-show="canEdit"
      :ref="instance => setEditor(`BASE:${field.key}`, instance as any)"
      :label="field.label"
      :field-key="field.key"
      :kind="field.kind"
      scope="BASE"
      :options="[]"
      :readonly="!canEdit"
      :disabled="editingDisabled"
      :on-save="value => saveOption({ field, scope: 'BASE' }, value)"
      :on-update="(id, value) => updateOption(field, id, value)"
      :on-remove="id => removeOption(field, id)"
    />
  </div>
</template>

<style scoped lang="scss">
.shape-group {
  margin: 4px 0;
  padding: 8px 12px;
  border: 1px solid var(--erp-color-border-subtle);
  border-radius: var(--erp-radius-control);
}

.shape-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.shape-delete {
  display: inline-flex;
  width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  color: var(--erp-color-text-secondary);

  &:hover:not(:disabled) {
    color: var(--erp-color-danger);
  }

  svg {
    width: 12px;
    height: 12px;
  }
}
</style>
