<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useTubeOrderFormContext } from '../form-context';

/** 换任务、去掉产品会清空已填内容，先问一声 */
const { entry, dialog, proposedProductIds, applyProductSelection, applyChange, cancelChange, onChangeDialogClosed } =
  useTubeOrderFormContext();

const closeRemove = () => {
  dialog.value = '';
};
</script>

<template>
  <AppWindowDialog
    :model-value="dialog === 'removeProducts'"
    title="移除已填写的产品"
    :width="540"
    @update:model-value="closeRemove"
  >
    <p>移除后会清空该产品的计划数量、加工厂、单价和预计回货日期，其他产品保留。</p>
    <template #footer>
      <ElButton @click="closeRemove">保留</ElButton>
      <ElButton type="primary" @click="applyProductSelection(proposedProductIds)">确认移除</ElButton>
    </template>
  </AppWindowDialog>
  <AppWindowDialog
    :model-value="dialog === 'change'"
    title="更换来源信息"
    :width="540"
    @update:model-value="cancelChange"
    @closed="onChangeDialogClosed"
  >
    <p>更换后将清空当前填写的{{ entry.categoryName }}数量和加工厂，并重新核对BOM。</p>
    <p class="mt-8px">更换生产任务单后，请重新选择产品。本次尚未保存，不会改变库存。</p>
    <template #footer>
      <ElButton @click="cancelChange">保留当前填写</ElButton>
      <ElButton type="primary" @click="applyChange">确认更换</ElButton>
    </template>
  </AppWindowDialog>
</template>
