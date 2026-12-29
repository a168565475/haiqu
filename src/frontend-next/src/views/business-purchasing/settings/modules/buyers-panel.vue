<script setup lang="ts">
import { reactive, ref } from 'vue';
import { createBuyer, deleteBuyer, fetchBizSettings, updateBuyer } from '@/api/businessPurchasing';
import type { BizFile, BuyerCompany } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { confirmDelete } from '../../shared/delete';
import FilePicker from '../../shared/file-picker.vue';
import { useSaving } from '../use-saving';

const buyers = defineModel<BuyerCompany[]>({ required: true });
const { saving, run } = useSaving();
const visible = ref(false);
const seals = ref<BizFile[]>([]);
const empty = { id: '', full_name: '', short_name: '', return_address: '', is_disabled: false, etag: '' };
const buyer = reactive<BuyerCompany>({ ...empty });

function open(row?: BuyerCompany) {
  Object.assign(buyer, empty, row);
  seals.value = row?.seal ? [row.seal] : [];
  visible.value = true;
}

async function submit() {
  const { id, etag, full_name, short_name, return_address, is_disabled } = buyer;
  const body = { full_name, short_name, return_address, is_disabled, seal_id: seals.value[0]?.id ?? null };
  const done = await run(() => (id ? updateBuyer(id, body, etag ?? '') : createBuyer(body)), '购货单位已保存。');
  if (!done) return;
  visible.value = false;
  buyers.value = (await fetchBizSettings()).buyers;
}
async function remove(row: BuyerCompany) {
  if (!(await confirmDelete(`删除购货单位 ${row.full_name}？`))) return;
  if (!(await run(() => deleteBuyer(row.id, row.etag ?? ''), '已删除。'))) return;
  buyers.value = (await fetchBizSettings()).buyers;
}
defineExpose({ open });
</script>

<template>
  <ElTable :data="buyers" row-key="id">
    <ElTableColumn label="名称" prop="full_name" min-width="220" />
    <ElTableColumn label="简称" prop="short_name" width="120" />
    <ElTableColumn label="合同寄回地址" prop="return_address" min-width="300" show-overflow-tooltip />
    <ElTableColumn label="公章" width="90">
      <template #default="{ row }">{{ row.has_seal ? '有' : '没有' }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="90">
      <template #default="{ row }">{{ row.is_disabled ? '停用' : '在用' }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="130">
      <template #default="{ row }">
        <ElButton link type="primary" @click="open(row)">修改</ElButton>
        <ElButton link type="danger" @click="remove(row)">删除</ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
  <AppWindowDialog v-model="visible" :title="buyer.id ? '修改购货单位' : '添加购货单位'" :width="560">
    <ElForm label-position="top" @submit.prevent="submit">
      <ElFormItem label="名称" required><ElInput v-model="buyer.full_name" maxlength="255" /></ElFormItem>
      <ElFormItem label="简称"><ElInput v-model="buyer.short_name" maxlength="50" /></ElFormItem>
      <ElFormItem label="合同寄回地址">
        <ElInput v-model="buyer.return_address" type="textarea" autosize maxlength="500" />
      </ElFormItem>
      <ElFormItem label="公章">
        <FilePicker v-model="seals" label="公章" :limit="1" :pasting="visible" />
      </ElFormItem>
      <ElCheckbox v-if="buyer.id" v-model="buyer.is_disabled">停用</ElCheckbox>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
