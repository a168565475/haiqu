<script setup lang="ts">
import { useOrderFormContext } from '../form-context';

/** 批次填写时的冲突、未确认结果和已保存提示 */
const {
  router,
  isBatchMode,
  batchConflict,
  sourceError,
  sourceLoading,
  saving,
  pendingSupplierBatch,
  submitPendingSupplierBatch,
  loadGroup,
  back,
  group,
  lastSupplierBatch
} = useOrderFormContext();

const openCombinedGroup = (id: string) => router.push({ name: 'purchase-group-detail', params: { id } });
</script>

<template>
  <template v-if="isBatchMode">
    <ElAlert
      v-if="batchConflict || sourceError"
      class="flex-none"
      type="warning"
      :title="batchConflict || sourceError"
      :closable="false"
      show-icon
    >
      <ElButton v-if="pendingSupplierBatch" link type="primary" :disabled="saving" @click="submitPendingSupplierBatch">
        重试本次保存
      </ElButton>
      <ElButton v-else link type="primary" :disabled="sourceLoading" @click="loadGroup(true)">
        重新读取采购需求版本（保留输入）
      </ElButton>
      <ElButton link type="primary" @click="back">查看采购需求已有批次</ElButton>
    </ElAlert>
    <ElAlert
      v-if="group?.combined_into_group_id"
      class="flex-none"
      type="info"
      title="后续批次请在合并采购需求中填写。"
      :closable="false"
      show-icon
    >
      <ElButton link type="primary" @click="openCombinedGroup(group.combined_into_group_id)">打开合并采购需求</ElButton>
    </ElAlert>
    <ElAlert
      v-if="lastSupplierBatch"
      class="flex-none"
      type="success"
      :title="`第 ${lastSupplierBatch.number} 批已保存 · ${lastSupplierBatch.supplierName} · ${lastSupplierBatch.lineCount} 项 · 待统一确认`"
      :closable="false"
      show-icon
    />
  </template>
</template>
