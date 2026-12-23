<script setup lang="ts">
import { computed } from 'vue';
import { materialIssueProductImageUrl } from '@/api/materialIssues';
import { formatDateTime } from '@/utils/format';
import { isTaskIssueScope, taskIssueLabels } from '@/types/materialIssue';
import type { MaterialIssue } from '@/types/materialIssue';
import ProductStrip from '../../issue-form/modules/product-strip.vue';
import { isTaskIssue } from '../issue-lines';
import { referenceText, stockEffect } from '../issue-texts';

/** 头部放不下的资料：产品或领料范围、参考数量、经办人、备注和库存处理方式 */
const props = defineProps<{ issue: MaterialIssue }>();

const singleProduct = computed(() =>
  props.issue.assembly_products || isTaskIssue(props.issue) ? null : props.issue.product
);
const imageUrl = computed(() => {
  const taskId = props.issue.production_task?.id;
  const imageId = singleProduct.value?.image_file_id;
  return taskId && imageId ? materialIssueProductImageUrl(taskId, imageId) : '';
});

const facts = computed(() => {
  const { issue } = props;
  const reference = referenceText(issue);
  const list: Array<{ label: string; value: string }> = [];
  if (issue.assembly_products) {
    const batches = issue.assembly_products.map(item => `${item.label} ${item.sets} 套`);
    list.push({ label: '本批装配', value: batches.join('、') });
  } else if (isTaskIssueScope(issue.issue_scope)) {
    list.push({ label: '领料范围', value: taskIssueLabels[issue.issue_scope] });
  }
  if (reference) list.push({ label: '本次参考数量', value: reference });
  if (issue.is_warehouse_direct) {
    list.push({ label: '仓库经办人', value: issue.issued_by?.name || issue.created_by.name });
  }
  // 已出库和已退回的单据在审核记录里看制单和提交
  if (!['ISSUED', 'RETURNED'].includes(issue.status)) {
    list.push(
      { label: '制单人', value: issue.created_by.name },
      { label: '提交时间', value: formatDateTime(issue.submitted_at) }
    );
  }
  list.push({ label: '备注', value: issue.remark || '—' }, { label: '库存处理', value: stockEffect(issue) });
  return list;
});
</script>

<template>
  <div class="flex flex-wrap items-start gap-x-40px gap-y-12px">
    <ProductStrip v-if="singleProduct" :products="[singleProduct]" :image-url="imageUrl" />
    <dl class="facts">
      <div v-for="fact in facts" :key="fact.label">
        <dt>{{ fact.label }}</dt>
        <dd :data-fact="fact.label">{{ fact.value }}</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.facts {
  display: flex;
  min-width: 0;
  flex: 1 1 480px;
  flex-wrap: wrap;
  gap: 8px 32px;

  > div {
    min-width: 72px;
    max-width: 420px;
  }

  dt {
    color: var(--erp-color-text-secondary);
    line-height: 22px;
  }

  dd {
    line-height: 20px;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
}
</style>
