<script setup lang="ts">
import { materialAttributeFields } from '@/utils/materialAttributes';
import { purchaseMaterialSpecification } from '../../../purchaseMaterialDisplay';
import type { PurchaseLineDraft } from '../../types';

/** 规格只显示一行，鼠标停留时列出采购时保存的全部物料属性 */
defineProps<{ line: PurchaseLineDraft }>();
</script>

<template>
  <ElTooltip placement="top" :show-after="80" :persistent="false">
    <template #content>
      <dl class="material-attribute-tooltip">
        <div v-for="field in materialAttributeFields(line)" :key="field.key" class="flex gap-8px leading-22px">
          <dt class="min-w-48px opacity-70">{{ field.label }}</dt>
          <dd>{{ field.value }}</dd>
        </div>
      </dl>
    </template>
    <span class="block truncate">{{ purchaseMaterialSpecification(line) }}</span>
  </ElTooltip>
</template>
