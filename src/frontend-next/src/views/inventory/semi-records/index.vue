<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { onPageReturn } from '@/composables/usePageActive';
import { formatDate } from '@/utils/format';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { receiptNumbers } from '@/views/workshop/semi-receipts/receipt-display';
import DirectSemiReceiptPicker from '../DirectSemiReceiptPicker.vue';
import { semiConfirmGuide } from './confirm-docs';
import DetailDialog from './modules/detail-dialog.vue';
import InboundColumns from './modules/inbound-columns.vue';
import OutboundColumns from './modules/outbound-columns.vue';
import { recordStatus } from './record-display';
import { useRecordDetail } from './use-record-detail';
import { useSemiRecords } from './use-semi-records';

/** 点了引导才加载 */
const ConfirmGuide = defineAsyncComponent(() => import('./confirm-guide.vue'));

const router = useRouter();
const auth = useAuthStore();
const canConfirm = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_internalsemifinishedreceipt')
);
const directPicker = ref(false);

const list = useSemiRecords();
const { rows, total, loading, error, draft, state, hasFilters, outgoing, productLineId, load, search, reset } = list;
const recordDetail = useRecordDetail({ outgoing, canConfirm, list: () => list });
const { visible, actionError, confirming, deleting, open, remove } = recordDetail;

const canDirect = computed(() => !outgoing.value && canOpenPage('direct-semi-receipt', auth));
const title = computed(() => (outgoing.value ? '半成品出库记录' : '车间入库'));
const action = computed(() => (outgoing.value ? '出库' : '入库'));
const searchLabel = computed(() =>
  outgoing.value ? '出库单号、任务单号、产品或部位' : '搜索入库单号、生产订单、产品或部位'
);
const sources = computed(() =>
  outgoing.value ? { INTERNAL: '生产领用出库', EXTERNAL: '其他出库' } : { INTERNAL: '厂内入库', EXTERNAL: '外发入库' }
);

const guiding = ref(false);
function startGuide(row: SemiReceiptRecord) {
  guiding.value = true;
  open(row);
}
// 引导只管这一次打开的窗口
watch(visible, shown => {
  if (!shown) guiding.value = false;
});

/** 待入库单把“确认入库”放在外面，其余收进菜单 */
function rowActions(row: SemiReceiptRecord) {
  const pending = !outgoing.value && row.status === 'PENDING';
  const disabled = Boolean(confirming.value || deleting.value);
  return [
    ...(pending && canConfirm.value ? [{ key: 'confirm', label: '确认入库', disabled }] : []),
    { key: 'view', label: '查看' },
    ...(pending && row.can_delete ? [{ key: 'delete', label: '删除', danger: true, divided: true, disabled }] : [])
  ];
}

function select(row: SemiReceiptRecord, key: string) {
  if (key === 'delete') remove(row);
  else open(row);
}

function refresh() {
  actionError.value = '';
  return load();
}

// 换了方向或产品线就是另一批单据，正在看的详情要关掉
watch([outgoing, productLineId], recordDetail.close);
onMounted(load);
onPageReturn(() => {
  if (canDirect.value && !visible.value) load();
});
</script>

<template>
  <ListPage :title="title">
    <template #actions>
      <ElButton v-if="outgoing" @click="router.push({ name: 'material-inventory' })">材料汇总</ElButton>
      <ElButton :icon="Refresh" :loading="loading" @click="refresh">刷新</ElButton>
      <DocGuideEntry v-if="!outgoing && canConfirm" :guides="[semiConfirmGuide]" @pick="startGuide" />
      <ElButton v-if="canDirect" type="primary" :icon="Plus" @click="directPicker = true">直接入库</ElButton>
    </template>

    <template v-if="actionError" #notice>
      <ElAlert :title="actionError" type="error" show-icon @close="actionError = ''" />
    </template>

    <template #filters>
      <ListFilters :label="`筛选${title}`" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.search"
          class="w-224px!"
          :label="searchLabel"
          :placeholder="outgoing ? '单号、任务、产品或部位' : '单号、订单、产品或部位'"
          @search="search"
        />
        <ElSelect v-model="draft.source" placeholder="全部来源" :aria-label="`${action}来源`" @change="search">
          <ElOption label="全部来源" value="" />
          <ElOption v-for="(label, value) in sources" :key="value" :label="label" :value="value" />
        </ElSelect>
        <ElDatePicker
          v-model="draft.dates"
          class="w-256px! flex-none!"
          type="daterange"
          value-format="YYYY-MM-DD"
          :start-placeholder="`${action}开始日期`"
          :end-placeholder="`${action}结束日期`"
          @change="search"
        />
        <ElCheckbox v-if="!outgoing" v-model="draft.pending" @change="search">只看待入库</ElCheckbox>
      </ListFilters>
    </template>

    <ListTable
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      :error-title="`${title}加载失败`"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn :label="`任务单号 / ${action}单号`" min-width="158" fixed="left">
        <template #default="{ row }">
          <strong class="block ellipsis-text font-500" :title="row.production_order">
            {{ row.production_order || '—' }}
          </strong>
          <div class="ellipsis-text text-12px text-secondary" :title="receiptNumbers(row)">
            {{ row.receipt_number }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="`${action}来源`" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.source_display }}</template>
      </ElTableColumn>
      <OutboundColumns v-if="outgoing" :rows="rows" />
      <InboundColumns v-else />
      <ElTableColumn v-if="outgoing" label="出库日期" min-width="104">
        <template #default="{ row }">{{ formatDate(row.receipt_date) }}</template>
      </ElTableColumn>
      <ElTableColumn v-else label="入库日期 / 提交人" min-width="118">
        <template #default="{ row }">
          <div>{{ formatDate(row.receipt_date) }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.submitted_by" data-testid="submitter">
            {{ row.submitted_by || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="86">
        <template #default="{ row }"><StatusTag v-bind="recordStatus(row, outgoing)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" :width="outgoing ? 84 : 164" fixed="right">
        <template #default="{ row }">
          <RowActions :label="`${row.receipt_number}操作`" :actions="rowActions(row)" @select="select(row, $event)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? `没有符合当前条件的${action}记录` : `暂无${action}记录` }}</span>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <DirectSemiReceiptPicker v-if="directPicker && canDirect" v-model="directPicker" />
    <ConfirmGuide v-if="guiding" :record="recordDetail" @pick="startGuide" @close="guiding = false" />
    <DetailDialog :state="recordDetail" :outgoing="outgoing" :can-confirm="canConfirm" />
  </ListPage>
</template>
