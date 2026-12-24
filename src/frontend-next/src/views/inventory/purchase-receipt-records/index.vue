<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import { guideState } from '@/components/guide/guide-start';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import OutsourcingQualityDialog from '@/components/outsourcing/OutsourcingQualityDialog.vue';
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue';
import type { PurchaseReceiptRecord } from '@/types/inventory';
import { formatInboundProductField } from '@/views/procurement/purchaseOrderDetailDisplay';
import CountTabs from './modules/count-tabs.vue';
import { outsourcingQualityGuide, qualityGuide } from './quality-docs';
import { rowActions, rowNumber, rowStatus } from './quality-records';
import type { QualityRow, QualitySource } from './quality-records';
import { useQualityRecords } from './use-quality-records';
import { useRecordDetail } from './use-record-detail';

/** 点了引导才加载 */
const OutsourcingCheckGuide = defineAsyncComponent(() => import('./outsourcing-check-guide.vue'));

const router = useRouter();
const records = useQualityRecords();
const { source, outsourcing, sourceTabs, quality, statusTabs, keyword, page, pageSize, result, loading } = records;
const { loadError, countError, load, search, reset, changeTab, changePage, changePageSize } = records;
const {
  detailOpen,
  detailLoading,
  detailError,
  detail,
  detailRecord,
  receiptReference,
  openDetail,
  dropDetail,
  closeDetail
} = useRecordDetail();
const outsourcingDialog = ref<{ id: string; edit: boolean } | null>(null);

function switchSource(next: QualitySource) {
  closeDetail();
  outsourcingDialog.value = null;
  records.switchSource(next);
}

function runAction(row: QualityRow, key: string) {
  if ('receipt_number' in row) outsourcingDialog.value = { id: row.id, edit: key === 'confirm' };
  else if (key === 'confirm') router.push({ name: 'material-quality-confirmation', query: { receipt: row.id } });
  else openDetail(row as PurchaseReceiptRecord);
}

const auth = useAuthStore();
const sources = computed(() => sourceTabs.value.map(tab => tab.value));
const canCheck = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.quality_confirm_material')
);
const guides = computed(() => [
  ...(canCheck.value && sources.value.includes('PURCHASE') ? [qualityGuide] : []),
  ...(sources.value.includes('OUTSOURCING') ? [outsourcingQualityGuide] : [])
]);
const guiding = ref(false);
const checkDialog = ref<InstanceType<typeof OutsourcingQualityDialog>>();
function startOutsourcingCheck(id: string) {
  guiding.value = true;
  outsourcingDialog.value = { id, edit: true };
}
function startGuide(id: string, key: string) {
  if (key === outsourcingQualityGuide.key) startOutsourcingCheck(id);
  else router.push({ name: 'material-quality-confirmation', query: { receipt: id }, state: guideState });
}
// 引导只管这一次打开的窗口
watch(outsourcingDialog, dialog => {
  if (!dialog) guiding.value = false;
});

function refreshAfterQualityChange() {
  outsourcingDialog.value = null;
  changePage(1);
}
</script>

<template>
  <ListPage title="品质检验" data-testid="purchase-receipt-records-page">
    <template #actions>
      <DocGuideEntry :guides="guides" @pick="startGuide" />
      <CountTabs label="品质检验状态" :model-value="quality" :options="statusTabs" @change="changeTab" />
    </template>
    <template #notice>
      <ElAlert v-if="countError" title="部分检验数量加载失败，请重试。" type="warning" :closable="false" show-icon>
        <ElButton link type="primary" @click="load">重新加载</ElButton>
      </ElAlert>
    </template>
    <template #filters>
      <ListFilters label="品质检验查询" @search="search" @reset="reset">
        <CountTabs label="检验来源" :model-value="source" :options="sourceTabs" @change="switchSource" />
        <ListSearch
          v-model="keyword"
          label="搜索检验批次"
          :placeholder="outsourcing ? '任务单号 / 回货单号 / 加工厂' : '单号 / 品名 / 供应商'"
          :title="
            outsourcing
              ? '支持生产任务单号、回货单号、外发单号和加工厂'
              : '支持生产任务单号、入库单号、采购单号、品名和供应商'
          "
          maxlength="200"
          @search="search"
        />
      </ListFilters>
    </template>

    <ListTable
      :key="source"
      class="is-two-line"
      aria-label="品质检验记录"
      :rows="loading ? [] : result.data"
      :total="result.total"
      :page="page"
      :page-size="pageSize"
      :loading="loading"
      :error="loadError"
      error-title="无法显示检验记录"
      @retry="load"
      @update:page="changePage"
      @update:page-size="changePageSize"
    >
      <ElTableColumn label="生产任务单号" min-width="124" show-overflow-tooltip>
        <template #default="{ row }">{{ row.production_task_number || '—' }}</template>
      </ElTableColumn>
      <template v-if="outsourcing">
        <ElTableColumn prop="receipt_number" label="回货单号" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="order_number" label="外发单号" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="craft_name" label="工艺" min-width="104" show-overflow-tooltip />
        <ElTableColumn label="加工厂" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.factory_names.join('、') || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn prop="receipt_date" label="回货日期" min-width="104" />
        <ElTableColumn prop="received_by_name" label="登记人" min-width="84" show-overflow-tooltip />
      </template>
      <template v-else>
        <ElTableColumn label="入库单号 / 采购单号" min-width="138">
          <template #default="{ row }">
            <span class="block ellipsis-text" :title="row.inbound_number">{{ row.inbound_number }}</span>
            <span
              v-if="row.purchase_order_number !== row.inbound_number"
              class="block ellipsis-text text-12px text-secondary"
              :title="`采购单号 ${row.purchase_order_number || '—'}`"
            >
              {{ row.purchase_order_number || '—' }}
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="material_section_display" label="材料分区" min-width="76" show-overflow-tooltip />
        <ElTableColumn label="品名 / 货号" min-width="120">
          <template #default="{ row }">
            <span
              class="block ellipsis-text"
              :title="formatInboundProductField(row.product_summary ?? [], 'product_name')"
            >
              {{ formatInboundProductField(row.product_summary ?? [], 'product_name') }}
            </span>
            <span class="block ellipsis-text text-12px text-secondary">
              {{ formatInboundProductField(row.product_summary ?? [], 'item_number') }}
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="供应商" min-width="124" show-overflow-tooltip>
          <template #default="{ row }">{{ row.supplier_names.join('、') || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="采购批次" width="80">
          <template #default="{ row }">{{ row.batch_number == null ? '—' : `第 ${row.batch_number} 批` }}</template>
        </ElTableColumn>
        <ElTableColumn prop="line_count" label="材料项数" width="76" align="right" />
        <ElTableColumn prop="inbound_date" label="登记日期" min-width="96" />
        <ElTableColumn prop="received_by_name" label="登记人" min-width="80" show-overflow-tooltip />
      </template>
      <ElTableColumn label="状态" width="92">
        <template #default="{ row }"><StatusTag v-bind="rowStatus(row)" /></template>
      </ElTableColumn>
      <template v-if="quality === 'CHECKED'">
        <ElTableColumn label="检验人" min-width="80" show-overflow-tooltip>
          <template #default="{ row }">{{ row.checked_by_name || row.quality_confirmed_by_name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="检验时间" width="136">
          <template #default="{ row }">{{ formatDateTime(row.checked_at || row.quality_confirmed_at) }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="操作" width="164" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${rowNumber(row)} 更多操作`"
            :actions="rowActions(row, quality)"
            @select="runAction(row, $event)"
          />
        </template>
      </ElTableColumn>
      <template #empty>{{ quality === 'PENDING' ? '暂无待检批次' : '暂无已检验批次' }}</template>
    </ListTable>

    <OutsourcingQualityDialog
      v-if="outsourcingDialog"
      :id="outsourcingDialog.id"
      :key="outsourcingDialog.id"
      ref="checkDialog"
      :edit="outsourcingDialog.edit"
      @close="outsourcingDialog = null"
      @updated="refreshAfterQualityChange"
    />
    <OutsourcingCheckGuide
      v-if="guiding && checkDialog"
      :key="`guide:${outsourcingDialog?.id}`"
      :check="checkDialog"
      @pick="startOutsourcingCheck"
      @close="guiding = false"
    />
    <AppWindowDialog v-model="detailOpen" title="入库记录详情" width="80vw" :height="600" @closed="dropDetail">
      <div v-loading="detailLoading" class="min-h-120px">
        <ElAlert v-if="detailError" :title="detailError" type="error" :closable="false" show-icon />
        <PurchaseInboundHistory
          v-if="detail?.source === 'PURCHASE'"
          class="inbound-records"
          :purchase-order-id="detail.data.purchase_order_id"
          :inbounds="[detail.data]"
          :receipt-reference="receiptReference"
          embedded
          expand-single
        >
          <template #material-details="{ quantity }">
            <ReceiptRecordMaterialTables
              :receipt="{
                ...detail,
                productionTaskNumber: detailRecord?.production_task_number,
                formatQuantity: quantity
              }"
            />
          </template>
        </PurchaseInboundHistory>
      </div>
    </AppWindowDialog>
  </ListPage>
</template>

<style lang="scss">
@use '../inbound-records';
</style>
