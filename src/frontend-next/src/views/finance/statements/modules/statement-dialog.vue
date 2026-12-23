<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { StatementEditor } from '../use-statement-editor';
import ProductTable from './product-table.vue';
import StatementFacts from './statement-facts.vue';
import StatementForm from './statement-form.vue';
import StatementReceipts from './statement-receipts.vue';

/** 对账单详情、新增和编辑窗口；合计固定在底部，翻产品时也看得到 */
const props = defineProps<{ editor: StatementEditor }>();
const {
  dialog,
  mode,
  title,
  record,
  detailLoading,
  formError,
  uncertain,
  submitting,
  saveDisabled,
  quantities,
  amountPreview,
  closeDialog,
  save,
  refreshAfterReceipt
} = props.editor;
const viewing = computed(() => mode.value === 'detail');
</script>

<template>
  <AppWindowDialog
    v-model="dialog"
    :title="title"
    :width="1120"
    :auto-max-height-ratio="0.94"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="closeDialog"
    destroy-on-close
  >
    <div v-loading="detailLoading" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      <ElAlert
        v-if="uncertain"
        title="提交结果尚未确认。请重试原提交核实结果，当前内容不会重复创建。"
        type="warning"
        :closable="false"
      />
      <StatementFacts v-if="viewing && record" :record="record" />
      <StatementForm v-else-if="!viewing" :editor="editor" />
      <ProductTable :editor="editor" />
      <StatementReceipts
        v-if="viewing && record"
        :ref="editor.receiptSection"
        :statement="record"
        @changed="refreshAfterReceipt"
      />
    </div>
    <template #footer>
      <div class="w-full flex-y-center justify-end gap-8px">
        <div class="statement-summary mr-auto flex flex-wrap items-baseline gap-x-20px">
          <span class="text-secondary">数量合计：{{ quantities }}</span>
          <strong class="text-16px font-600 tabular-nums">
            对账金额：{{ viewing ? record?.amount : amountPreview }} 元
          </strong>
        </div>
        <ElButton :disabled="submitting || uncertain" @click="closeDialog()">{{ viewing ? '关闭' : '取消' }}</ElButton>
        <ElButton v-if="!viewing" type="primary" :loading="submitting" :disabled="saveDisabled" @click="save">
          {{ uncertain ? '重试原提交' : '保存对账单' }}
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
