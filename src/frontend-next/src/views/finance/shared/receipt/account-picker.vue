<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue';
import { isCancel } from 'axios';
import { fetchReceiptAccounts } from '@/api/financeReceipts';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { FinanceAccount } from '@/types/financeAccounts';
import { loadMessage } from '../request-error';

/** 选择收款账户，只列启用的人民币账户 */
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ select: [account: FinanceAccount] }>();

const PAGE_SIZE = 20;
const rows = ref<FinanceAccount[]>([]);
const q = ref('');
const page = ref(1);
const total = ref(0);
const loading = ref(false);
const error = ref('');
let controller: AbortController | undefined;

async function load(nextPage = 1) {
  page.value = nextPage;
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  try {
    const result = await fetchReceiptAccounts({ q: q.value, page: nextPage, page_size: PAGE_SIZE }, request.signal);
    if (controller !== request) return;
    rows.value = result.data;
    total.value = result.meta.total;
  } catch (cause) {
    if (controller === request && !isCancel(cause)) error.value = loadMessage(cause, '账户加载失败，请重试。');
  } finally {
    if (controller === request) loading.value = false;
  }
}

function cancel() {
  controller?.abort();
  controller = undefined;
}

watch(visible, open => {
  if (!open) {
    cancel();
    return;
  }
  q.value = '';
  rows.value = [];
  load();
});
onBeforeUnmount(cancel);
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="选择收款账户"
    :width="920"
    :min-width="280"
    :minimizable="false"
    destroy-on-close
  >
    <form class="mb-12px flex-y-center gap-12px" @submit.prevent="load()">
      <ListSearch
        v-model="q"
        class="w-224px!"
        label="搜索收款账户"
        placeholder="账户编码、名称、账号"
        @search="load()"
      />
      <ElButton type="primary" plain native-type="submit">查询</ElButton>
      <span class="text-secondary">仅启用的人民币账户</span>
    </form>
    <ElAlert v-if="error" class="mb-12px" :title="error" type="error" :closable="false" />
    <ElTable v-loading="loading" :data="rows" row-key="id" max-height="420">
      <ElTableColumn prop="code" label="编码" min-width="120" />
      <ElTableColumn prop="name" label="账户名称" min-width="180" />
      <ElTableColumn prop="category" label="类别" min-width="90" />
      <ElTableColumn prop="account_number" label="完整账号" min-width="220" />
      <ElTableColumn label="操作" width="84" fixed="right">
        <template #default="{ row }">
          <ElButton
            size="small"
            type="primary"
            plain
            :disabled="Boolean(error) || loading"
            @click="emit('select', row)"
          >
            选择
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <span v-if="error">账户未能加载，请重试</span>
        <span v-else-if="loading">正在加载账户…</span>
        <span v-else>暂无可用的人民币账户</span>
      </template>
    </ElTable>
    <template #footer>
      <div class="w-full flex-y-center gap-8px">
        <ElPagination
          class="mr-auto"
          :current-page="page"
          :page-size="PAGE_SIZE"
          :total="total"
          layout="prev, pager, next"
          @current-change="load"
        />
        <ElButton @click="visible = false">关闭</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
