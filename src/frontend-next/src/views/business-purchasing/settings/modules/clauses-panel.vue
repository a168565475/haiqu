<script setup lang="ts">
import type { TemplateContent } from '@/types/businessPurchasing';
import RichText from '../../shared/rich-text.vue';

const content = defineModel<TemplateContent>({ required: true });
const FIXED: Record<string, string> = { delivery: '{交期}', payment: '{付款方式}', packing: '{包装}' };
</script>

<template>
  <ElForm class="max-w-1200px p-16px" label-position="top" @submit.prevent>
    <ElFormItem
      v-for="row in content.clauses"
      :key="row.key"
      :label="FIXED[row.key] ? `${row.title}（${FIXED[row.key]} 会换成订单里填的）` : row.title"
    >
      <RichText v-model="row.body" class="clause-box" :label="row.title" />
    </ElFormItem>
    <ElFormItem label="寄回说明（{寄回地址} 会换成购货单位的地址）">
      <ElInput v-model="content.footer" type="textarea" autosize aria-label="寄回说明" />
    </ElFormItem>
  </ElForm>
</template>

<style scoped lang="scss">
.clause-box {
  width: 100%;
  padding: 5px 11px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  line-height: 22px;

  &:focus-within {
    border-color: var(--erp-color-focus);
  }

  :deep(.rich-text-box) {
    display: block;
    min-height: 22px;
  }
}
</style>
