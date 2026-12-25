<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { RouteLocationRaw } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Download, VideoPlay } from '@element-plus/icons-vue';
import { batchDownloadSupplierPurchaseSheets, downloadSupplierPurchaseSheetXlsx } from '@/api/purchaseOrders';
import { downloadBlob } from '@/utils/download';
import { formatDateTime } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import PublishDialog from './modules/publish-dialog.vue';
import { sheetErrorMessage, sheetMoney, sheetSource } from './sheet-display';
import { useSheetList } from './use-sheet-list';
import { useSheetPublish } from './use-sheet-publish';

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const { list, selected, packaging } = useSheetList();
const { rows, total, loading, error: loadError, state, load } = list;
const {
  publishing,
  publishConfirmVisible,
  pendingPublishIds,
  publishError,
  openPublishConfirm,
  closePublishConfirm,
  confirmBatchPublish
} = useSheetPublish({ packaging, loadError, load });

const downloading = ref(false);
const publishedSelected = computed(() => selected.value.filter(item => item.status === 'PUBLISHED'));
const draftSelected = computed(() => selected.value.filter(item => item.status === 'DRAFT'));
const busy = computed(() => publishing.value || downloading.value || publishConfirmVisible.value);
const locked = computed(() => busy.value || loading.value);
const canPublish = computed(
  () =>
    auth.user?.is_superuser ||
    (packaging.value
      ? auth.hasPermission('procurement.manage_packagingpurchase')
      : auth.moduleCan('procurement.publish_supplierpurchasesheet', 'procurement.submit_purchaseorder'))
);
const selectionReady = computed(() => !locked.value && !loadError.value && selected.value.length > 0);
const publishReady = computed(
  () =>
    canPublish.value &&
    selectionReady.value &&
    selected.value.length <= 100 &&
    draftSelected.value.length === selected.value.length
);
const downloadReady = computed(() => selectionReady.value && publishedSelected.value.length === selected.value.length);

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asSheet = (row: unknown) => row as SupplierPurchaseSheet;

/** 包材采购表编辑完要回到原来的范围，所以带上当前参数 */
const editorRoute = (row: SupplierPurchaseSheet): RouteLocationRaw => ({
  name: 'supplier-purchase-sheet-editor',
  params: { id: row.id },
  ...(packaging.value ? { query: route.query } : {})
});

async function runDownload(action: () => Promise<void>, fallback: string): Promise<void> {
  downloading.value = true;
  try {
    await action();
  } catch (error) {
    ElMessage.error(sheetErrorMessage(error, fallback));
  } finally {
    downloading.value = false;
  }
}

function downloadXlsx(row: SupplierPurchaseSheet) {
  return runDownload(
    async () =>
      downloadBlob(await downloadSupplierPurchaseSheetXlsx(row.id), `${row.sheet_number}_V${row.version_number}.xlsx`),
    'Excel 下载失败。'
  );
}

async function batchDownload(): Promise<void> {
  if (!downloadReady.value) return;
  const ids = publishedSelected.value.map(item => item.id);
  await runDownload(
    async () => downloadBlob(await batchDownloadSupplierPurchaseSheets(ids), '供应商采购表Excel.zip'),
    '批量下载 Excel 失败。'
  );
}

function openBatchPublish(): void {
  if (publishReady.value) openPublishConfirm(draftSelected.value.map(item => item.id));
}

type SheetAction = 'edit' | 'xlsx';

const rowActions = (row: SupplierPurchaseSheet): Array<RowAction<SheetAction>> => [
  { key: 'edit', label: row.status === 'DRAFT' ? '编辑' : '查看', disabled: locked.value },
  { key: 'xlsx', label: '下载 Excel', disabled: locked.value }
];

function handleRowAction(key: SheetAction, row: SupplierPurchaseSheet): void {
  if (locked.value) return;
  if (key === 'edit') router.push(editorRoute(row));
  else downloadXlsx(row);
}

function changePage(page: number): void {
  if (!locked.value) list.changePage(page);
}

function changePageSize(size: number): void {
  if (!locked.value) list.changePageSize(size);
}

onMounted(load);
</script>

<template>
  <ListPage title="供应商采购表">
    <template #actions>
      <ElButton :disabled="busy" @click="router.push({ name: 'purchase-contract-templates' })">模板管理</ElButton>
      <ElButton
        data-testid="sheet-batch-download"
        :icon="Download"
        :loading="downloading"
        :disabled="!downloadReady"
        @click="batchDownload"
      >
        批量下载Excel
      </ElButton>
      <ElButton
        data-testid="sheet-batch-publish"
        type="primary"
        :icon="VideoPlay"
        :loading="publishing"
        :disabled="!publishReady"
        :title="canPublish ? '请选择1至100张草稿采购表' : '没有发布采购表权限'"
        @click="openBatchPublish"
      >
        批量发布（{{ selected.length }}）
      </ElButton>
    </template>

    <div class="flex shrink-0 flex-wrap items-center gap-x-16px px-20px pb-14px" data-testid="sheet-selection">
      <span>
        已选择 {{ selected.length }} 张 · 草稿 {{ draftSelected.length }} 张 · 已发布 {{ publishedSelected.length }} 张
      </span>
      <span class="ml-auto text-secondary">
        {{ canPublish ? '草稿可编辑，发布后只读' : '当前账号没有发布权限' }}
      </span>
    </div>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="loadError"
      error-title="采购表加载失败"
      @selection-change="selected = $event"
      @retry="load"
      @update:page="changePage"
      @update:page-size="changePageSize"
    >
      <ElTableColumn type="selection" width="48" align="center" fixed="left" :selectable="() => !locked" />
      <ElTableColumn label="采购表编号" min-width="144" fixed="left">
        <template #default="{ row }">
          <CellLink v-if="!busy" :to="editorRoute(asSheet(row))" :text="row.sheet_number" />
          <template v-else>{{ row.sheet_number }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="任务/打样单号" min-width="112" show-overflow-tooltip>
        <template #default="{ row }">{{ sheetSource(asSheet(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="第几次下单" width="80">
        <template #default="{ row }">
          {{ row.purchase_batch_number == null ? '—' : `第 ${row.purchase_batch_number} 次` }}
        </template>
      </ElTableColumn>
      <ElTableColumn prop="supplier_name_snapshot" label="供应商" min-width="142" show-overflow-tooltip />
      <ElTableColumn prop="template_name" label="模板" min-width="112" show-overflow-tooltip />
      <ElTableColumn label="金额" min-width="100" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ sheetMoney(row.total_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <StatusTag :label="row.status_display" :tone="row.status === 'PUBLISHED' ? 'done' : 'neutral'" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="更新人" min-width="80" show-overflow-tooltip>
        <template #default="{ row }">{{ row.updated_by_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="172" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.sheet_number} 选择操作`"
            :actions="rowActions(asSheet(row))"
            @select="handleRowAction($event, asSheet(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">暂无供应商采购表</strong>
        <p class="text-secondary">确认采购单后自动生成采购表</p>
      </template>
    </ListTable>

    <PublishDialog
      :visible="publishConfirmVisible"
      :count="pendingPublishIds.length"
      :publishing="publishing"
      :error="publishError"
      @cancel="closePublishConfirm"
      @confirm="confirmBatchPublish"
    />
  </ListPage>
</template>
