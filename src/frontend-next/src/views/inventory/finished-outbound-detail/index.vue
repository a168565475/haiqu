<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchFinishedGoodsOutbound } from '@/api/inventory';
import { apiErrorMessage } from '@/utils/api-error';
import { formatAmount, formatDateTime, formatQuantity } from '@/utils/format';
import ProtectedAttachmentLink from '@/components/common/ProtectedAttachmentLink.vue';
import ProtectedImage from '@/components/common/ProtectedImage.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import type { FinishedGoodsOutboundDetail, FinishedGoodsOutboundLine } from '@/types/inventory';

const route = useRoute();
const router = useRouter();
const detail = ref<FinishedGoodsOutboundDetail | null>(null);
const loading = ref(false);
const errorMessage = ref('');
let latest = 0;

const fee = (value: string | number | null | undefined) => formatAmount(String(value || 0), '');
const place = (line: FinishedGoodsOutboundLine) =>
  [line.warehouse_name || '—', line.zone_name, line.location_number || '—'].filter(Boolean).join(' / ');

const taskNumbers = computed(() => {
  const current = detail.value;
  if (!current) return '';
  const numbers = new Set(current.lines.map(line => line.task_number_snapshot).filter(Boolean));
  return [...numbers].join('、') || current.task_number_snapshot || current.production_task_number || '—';
});
const headline = computed(() => {
  const current = detail.value;
  if (!current) return [];
  return [
    { label: '任务单号 / 原单号', value: taskNumbers.value },
    { label: '出货日期', value: current.shipment_date || '—' },
    {
      label: '出库负责人',
      value: current.responsible_employee_name || current.responsible_name_snapshot || '—'
    },
    { label: '装卸费用', value: fee(current.loading_fee) },
    { label: '其他费用', value: fee(current.other_fee) }
  ];
});
const recordFacts = computed(() => {
  const current = detail.value;
  if (!current) return [];
  return [
    { label: '制单人', value: current.outbound_by_name },
    { label: '生成时间', value: formatDateTime(current.outbound_at) },
    { label: '备注', value: current.remark }
  ];
});

async function load() {
  latest += 1;
  const current = latest;
  loading.value = true;
  errorMessage.value = '';
  detail.value = null;
  try {
    const result = await fetchFinishedGoodsOutbound(String(route.params.outboundId || ''));
    if (current === latest) detail.value = result;
  } catch (cause) {
    if (current === latest) errorMessage.value = apiErrorMessage(cause, { fallback: '出货单读取失败，请重试。' });
  } finally {
    if (current === latest) loading.value = false;
  }
}

/** 带回来时的筛选条件 */
function goBack() {
  router.push({ name: 'finished-goods-outbounds', query: route.query });
}

watch(() => route.params.outboundId, load, { immediate: true });
onBeforeUnmount(() => {
  latest += 1;
});
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="出货单加载失败" @retry="load">
    <template #actions><ElButton @click="goBack">返回出库记录</ElButton></template>
    <section v-if="detail" class="h-full flex-col gap-12px overflow-auto" aria-label="出货单详情">
      <DetailHeader class="shrink-0" :title="`出货单 ${detail.outbound_number}`" :facts="headline">
        <template #actions>
          <ElButton @click="load">刷新</ElButton>
          <ElButton @click="goBack">返回出库记录</ElButton>
        </template>
      </DetailHeader>

      <PagePanel class="shrink-0" title="出库明细" :note="`共 ${detail.lines.length} 条`" flush>
        <ElTable :data="detail.lines" row-key="id" empty-text="暂无出库明细">
          <ElTableColumn label="任务单号 / 原单号" min-width="150" fixed="left" show-overflow-tooltip>
            <template #default="{ row }">{{ row.task_number_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="品名" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.product_name_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="颜色" min-width="88" show-overflow-tooltip>
            <template #default="{ row }">{{ row.actual_color || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="规格" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.specification_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="材质" min-width="88" show-overflow-tooltip>
            <template #default="{ row }">{{ row.material_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="产品编码 / 货号" min-width="124">
            <template #default="{ row }">
              <div class="ellipsis-text" :title="row.product_code_snapshot">{{ row.product_code_snapshot || '—' }}</div>
              <div class="ellipsis-text text-12px text-secondary" :title="row.item_number_snapshot">
                {{ row.item_number_snapshot || '—' }}
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn label="订单数量" min-width="96" align="right" show-overflow-tooltip>
            <template #default="{ row }">{{ formatQuantity(row.order_quantity, row.unit_name) }}</template>
          </ElTableColumn>
          <ElTableColumn label="入库数量" min-width="96" align="right" show-overflow-tooltip>
            <template #default="{ row }">{{ formatQuantity(row.received_quantity, row.unit_name) }}</template>
          </ElTableColumn>
          <ElTableColumn label="出库数量" min-width="96" align="right" show-overflow-tooltip>
            <template #default="{ row }">
              <strong class="font-600">{{ formatQuantity(row.outbound_quantity, row.unit_name) }}</strong>
            </template>
          </ElTableColumn>
          <ElTableColumn label="仓库 / 库区 / 库位" min-width="170" show-overflow-tooltip>
            <template #default="{ row }">{{ place(row) }}</template>
          </ElTableColumn>
          <ElTableColumn label="来源入库批次" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ row.receipt_number || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="每箱数量" min-width="80" align="right">
            <template #default="{ row }">{{ formatQuantity(row.quantity_per_box) }}</template>
          </ElTableColumn>
          <ElTableColumn label="整箱 / 尾数" min-width="90" align="right">
            <template #default="{ row }">{{ row.box_count }} / {{ formatQuantity(row.tail_quantity) }}</template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>

      <PagePanel class="shrink-0" title="制单信息">
        <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="recordFacts" :label-width="64" />
      </PagePanel>

      <PagePanel v-if="detail.loading_images?.length" class="shrink-0" title="装卸图片">
        <div class="flex flex-wrap gap-12px">
          <ProtectedAttachmentLink
            v-for="image in detail.loading_images"
            :key="image.id || image.url"
            :src="image.url"
            :filename="image.name || '装卸图片'"
          >
            <ProtectedImage class="loading-image" :src="image.url" :alt="image.name || '装卸图片'" />
          </ProtectedAttachmentLink>
        </div>
      </PagePanel>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.loading-image {
  display: block;
  width: 140px;
  height: 100px;
  object-fit: cover;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
}
</style>
