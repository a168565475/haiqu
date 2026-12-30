<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Download, Plus, Refresh } from '@element-plus/icons-vue';
import { exportBizSamples, fetchBizOptions, fetchBizSamples } from '@/api/businessPurchasing';
import { useListPage } from '@/hooks/use-list-page';
import { downloadBlob } from '@/utils/download';
import { formatDate, formatQuantity } from '@/utils/format';
import type { BizOptions, Sample, SampleRefund } from '@/types/businessPurchasing';
import type { StatusTone } from '@/components/list/status-tone';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { bizError, useBizAccess } from '../shared/biz-access';
import { removeSample } from '../shared/delete';
import { paymentTone, yuan } from '../shared/payment-status';
import SampleDialog from './modules/sample-dialog.vue';

const route = useRoute();
const router = useRouter();
const can = useBizAccess();
const options = ref<BizOptions>();
const dialog = useTemplateRef<InstanceType<typeof SampleDialog>>('dialog');
const chosen = (filters: object) => Object.fromEntries(Object.entries(filters).filter(([, value]) => value));
const list = useListPage<
  Sample,
  { q: string; supplier: string; purchaser: string; salesperson: string; ordered: string; refund: string; fee: string }
>({
  filters: () => ({ q: '', supplier: '', purchaser: '', salesperson: '', ordered: '', refund: '', fee: '' }),
  ordering: '',
  fetch: state => fetchBizSamples({ page: state.page, page_size: state.pageSize, ...chosen(state.filters) }),
  errorMessage: error => bizError(error, '样品单加载失败，请稍后重试。'),
  refreshOnReturn: true
});
const { rows, total, loading, error: listError, draft, state, hasFilters } = list;

const remove = async (id: string) => {
  if (await removeSample(id)) list.load();
};

const refundTone: Record<SampleRefund, StatusTone> = {
  '': 'neutral',
  WAITING: 'waiting',
  REFUNDED: 'done',
  OFFSET: 'done',
  NOT_NEEDED: 'neutral'
};
const sales = computed(() => options.value?.employees.filter(row => row.jobs.includes('salesperson')) ?? []);
const purchasers = computed(() => options.value?.employees.filter(row => row.jobs.includes('purchaser')) ?? []);

const exporting = ref(false);
async function download() {
  exporting.value = true;
  try {
    const { blob, filename } = await exportBizSamples(chosen(state.filters));
    downloadBlob(blob, filename ?? '样品登记.xlsx');
  } catch (error) {
    ElMessage.error(bizError(error, '导出失败，请重试。'));
  } finally {
    exporting.value = false;
  }
}

/** 从付款页、工作台点过来的，直接打开那一张 */
watch(
  [() => (route.name === 'biz-samples' ? route.query.sample : undefined), options],
  ([sample, ready]) => {
    if (typeof sample !== 'string' || !ready) return;
    dialog.value?.open(sample);
    const { sample: _sample, ...query } = route.query;
    router.replace({ query });
  },
  { flush: 'post' }
);

onMounted(async () => {
  list.load();
  options.value = await fetchBizOptions().catch(() => undefined);
});
</script>

<template>
  <ListPage title="样品单">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton :icon="Download" :loading="exporting" @click="download">导出</ElButton>
      <ElButton v-if="can('change_bizorder')" type="primary" :icon="Plus" @click="dialog?.open()">新建样品单</ElButton>
    </template>
    <template #filters>
      <ListFilters label="样品单查询" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索样品单"
          :placeholder="options?.sees_supplier ? '编号、供应商、样品' : '编号、样品'"
          @search="list.search"
        />
        <ElSelect
          v-if="options?.sees_supplier"
          v-model="draft.supplier"
          clearable
          filterable
          aria-label="供应商"
          placeholder="供应商：全部"
        >
          <ElOption
            v-for="row in options?.suppliers"
            :key="row.id"
            :label="row.short_name || row.full_name"
            :value="row.id"
          />
        </ElSelect>
        <ElSelect v-model="draft.purchaser" clearable filterable aria-label="采购" placeholder="采购：全部">
          <ElOption v-for="row in purchasers" :key="row.id" :label="row.name" :value="row.id" />
        </ElSelect>
        <ElSelect v-model="draft.salesperson" clearable filterable aria-label="业务" placeholder="业务：全部">
          <ElOption v-for="row in sales" :key="row.id" :label="row.name" :value="row.id" />
        </ElSelect>
        <ElSelect v-model="draft.fee" clearable aria-label="样品费" placeholder="样品费：全部">
          <ElOption label="没付" value="UNPAID" />
          <ElOption label="付了" value="PAID" />
        </ElSelect>
        <ElSelect v-model="draft.ordered" clearable aria-label="是否下单" placeholder="下单：全部">
          <ElOption label="下单了" value="YES" />
          <ElOption label="没下单" value="NO" />
          <ElOption label="还没定" value="OPEN" />
        </ElSelect>
        <ElSelect v-model="draft.refund" clearable aria-label="样品费返还" placeholder="返还：全部">
          <ElOption label="待退" value="WAITING" />
          <ElOption label="已退" value="REFUNDED" />
          <ElOption label="抵货款" value="OFFSET" />
          <ElOption label="不用退" value="NOT_NEEDED" />
        </ElSelect>
      </ListFilters>
    </template>
    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="listError"
      error-title="样品单加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="样品单编号" min-width="150" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <ElButton class="px-0!" link type="primary" @click="dialog?.open(row.id)">{{ row.sample_no }}</ElButton>
        </template>
      </ElTableColumn>
      <ElTableColumn
        v-if="options?.sees_supplier"
        label="供应商"
        prop="supplier_name"
        min-width="110"
        show-overflow-tooltip
      />
      <ElTableColumn label="采购" prop="purchaser" width="90" show-overflow-tooltip />
      <ElTableColumn label="业务" prop="salesperson" width="90" show-overflow-tooltip />
      <ElTableColumn label="样品名称" prop="name" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="数量" width="80" align="right">
        <template #default="{ row }">{{ formatQuantity(row.quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="样品费" width="100" align="right">
        <template #default="{ row }">{{ row.fee && !Number(row.fee) ? '免费' : yuan(row.fee) }}</template>
      </ElTableColumn>
      <ElTableColumn label="支付日期" width="110">
        <template #default="{ row }">
          <template v-if="row.fee_paid_on">{{ formatDate(row.fee_paid_on) }}</template>
          <StatusTag
            v-else-if="row.payment_status"
            :label="row.payment_label"
            :tone="paymentTone[(row as Sample).payment_status || 'PENDING']"
          />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="样品交期" width="110">
        <template #default="{ row }">{{ formatDate(row.due_on) }}</template>
      </ElTableColumn>
      <ElTableColumn label="是否下单" width="90">
        <template #default="{ row }">
          <StatusTag v-if="row.is_ordered" label="是" tone="done" />
          <StatusTag v-else-if="row.is_ordered === false" label="否" tone="neutral" />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="样品费返还" width="150">
        <template #default="{ row }">
          <StatusTag v-if="row.refund" :label="row.refund_label" :tone="refundTone[(row as Sample).refund]" />
          <template v-else>—</template>
          <span v-if="row.offset_order" class="ml-6px text-12px text-secondary">{{ row.offset_order.order_no }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="异常情况说明" prop="remark" min-width="180" show-overflow-tooltip />
      <ElTableColumn v-if="can('change_bizorder')" label="操作" width="76" align="center" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" plain type="danger" @click="remove(row.id)">删除</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的样品单' : '还没有样品单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
    <SampleDialog v-if="options" ref="dialog" :options="options" @saved="list.load" />
  </ListPage>
</template>
