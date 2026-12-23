<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Refresh } from '@element-plus/icons-vue';
import { fetchMaterialInventorySummary, fetchMaterialOrderIssues, fetchMaterialOrderPurchases } from '@/api/inventory';
import { apiErrorMessage } from '@/utils/api-error';
import { compactDecimal } from '@/utils/compactDecimal';
import { formatDateTime } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import type { MaterialInventorySummary, MaterialOrderIssue, MaterialOrderPurchase } from '@/types/inventory';
import { hasWeight, numberText, purchaseQuantityText, stockCards, stockUnit } from './stock-text';

const route = useRoute();
const router = useRouter();
const stockItemId = computed(() => String(route.params.stockItemId || ''));
const identityKey = computed(() =>
  typeof route.query.identity_key === 'string' ? route.query.identity_key : undefined
);
const activeTab = ref(route.query.tab === 'purchases' ? 'purchases' : 'issues');
const summary = ref<MaterialInventorySummary | null>(null);
const purchases = ref<MaterialOrderPurchase[]>([]);
const issues = ref<MaterialOrderIssue[]>([]);
const loading = ref(true);
const error = ref('');
let latest = 0;

const title = computed(
  () => [summary.value?.material_number, summary.value?.material_name].filter(Boolean).join(' · ') || '材料库存详情'
);
const facts = computed(() =>
  summary.value
    ? [
        { label: '品类', value: summary.value.category || '—' },
        { label: '规格', value: summary.value.specification || '无规格' },
        { label: '颜色', value: summary.value.color || '无颜色' }
      ]
    : []
);
const showZoneWeight = computed(() => Boolean(summary.value && hasWeight(summary.value)));

async function load() {
  latest += 1;
  const request = latest;
  loading.value = true;
  error.value = '';
  try {
    const [summaryData, purchaseData, issueData] = await Promise.all([
      fetchMaterialInventorySummary(stockItemId.value, identityKey.value),
      fetchMaterialOrderPurchases(stockItemId.value, identityKey.value),
      fetchMaterialOrderIssues(stockItemId.value, identityKey.value)
    ]);
    if (request !== latest) return;
    summary.value = summaryData;
    purchases.value = purchaseData;
    issues.value = issueData;
  } catch (cause) {
    if (request === latest) error.value = apiErrorMessage(cause, { fallback: '材料库存详情加载失败。' });
  } finally {
    if (request === latest) loading.value = false;
  }
}

watch(activeTab, tab => router.replace({ query: { ...route.query, tab } }));
watch([stockItemId, identityKey], () => {
  // 从详情跳到别的页面时路由参数也会变空，不能拿空编号去查
  if (stockItemId.value) load();
});
onMounted(load);
onBeforeUnmount(() => {
  latest += 1;
});

const qualityLabels: Record<string, string> = { AVAILABLE: '合格可用', DEFECTIVE: '不良隔离' };
</script>

<template>
  <PageState :loading="loading" :error="error" error-title="材料库存详情加载失败" @retry="load">
    <section
      v-if="summary"
      class="h-full flex-col gap-12px overflow-auto"
      aria-label="材料库存详情"
      data-testid="material-inventory-detail"
    >
      <DetailHeader class="shrink-0" :title="title" :facts="facts">
        <template #actions><ElButton :icon="Refresh" @click="load">刷新</ElButton></template>
      </DetailHeader>

      <dl class="grid grid-cols-4 shrink-0 gap-12px">
        <div
          v-for="card in stockCards(summary)"
          :key="card.label"
          class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
          data-testid="stock-card"
        >
          <dt class="text-secondary">{{ card.label }}</dt>
          <dd class="mt-4px flex flex-wrap items-baseline gap-x-12px">
            <strong class="text-20px font-600 leading-28px">{{ card.value }}</strong>
            <small v-if="card.weight" class="text-secondary">{{ card.weight }}</small>
          </dd>
        </div>
      </dl>

      <PagePanel class="shrink-0" title="订单追溯">
        <ElTabs v-model="activeTab">
          <ElTabPane label="订单领用" name="issues">
            <ElTable :data="issues" empty-text="暂无已确认领料记录">
              <ElTableColumn prop="production_task_number" label="生产任务单号" min-width="150" show-overflow-tooltip />
              <ElTableColumn label="领料单号" min-width="150">
                <template #default="{ row }">
                  <CellLink
                    :to="{ name: 'material-issue-detail', params: { issueId: row.material_issue_id } }"
                    :text="row.issue_number"
                  />
                </template>
              </ElTableColumn>
              <ElTableColumn prop="workshop" label="车间" min-width="110" show-overflow-tooltip />
              <ElTableColumn prop="recipient" label="领料人" min-width="100" show-overflow-tooltip />
              <ElTableColumn label="确认数量" min-width="120" align="right">
                <template #default="{ row }">{{ numberText(row.issued_quantity) }} {{ row.unit }}</template>
              </ElTableColumn>
              <ElTableColumn prop="reviewer" label="仓库确认人" min-width="110" show-overflow-tooltip />
              <ElTableColumn label="确认时间" width="150">
                <template #default="{ row }">{{ formatDateTime(row.reviewed_at) }}</template>
              </ElTableColumn>
            </ElTable>
          </ElTabPane>
          <ElTabPane label="订单采购" name="purchases">
            <ElTable :data="purchases" empty-text="暂无关联采购记录">
              <ElTableColumn prop="production_task_number" label="生产任务单号" min-width="160" show-overflow-tooltip />
              <ElTableColumn prop="purchase_order_number" label="采购单号" min-width="160" show-overflow-tooltip />
              <ElTableColumn label="采购数量" min-width="120" align="right">
                <template #default="{ row }">{{ purchaseQuantityText(summary, row, 'ordered') }}</template>
              </ElTableColumn>
              <ElTableColumn label="实际入库" min-width="120" align="right">
                <template #default="{ row }">{{ purchaseQuantityText(summary, row, 'accepted') }}</template>
              </ElTableColumn>
              <ElTableColumn label="待入库" min-width="120" align="right">
                <template #default="{ row }">{{ purchaseQuantityText(summary, row, 'pending') }}</template>
              </ElTableColumn>
            </ElTable>
          </ElTabPane>
        </ElTabs>
      </PagePanel>

      <PagePanel class="shrink-0" title="库区余额" flush data-testid="stock-zones">
        <ElTable :data="summary.zones" empty-text="暂无库区余额">
          <ElTableColumn prop="warehouse_name" label="材料仓" min-width="160" show-overflow-tooltip />
          <ElTableColumn prop="zone_name" label="库区" min-width="140" show-overflow-tooltip />
          <ElTableColumn label="品质" width="110">
            <template #default="{ row }">{{ qualityLabels[row.quality] ?? row.quality }}</template>
          </ElTableColumn>
          <ElTableColumn v-if="showZoneWeight" label="库存重量（kg）" min-width="130" align="right">
            <template #default="{ row }">{{ compactDecimal(row.weight_quantity, '待核对') }}</template>
          </ElTableColumn>
          <ElTableColumn label="数量" min-width="130" align="right">
            <template #default="{ row }">{{ numberText(row.quantity) }} {{ summary && stockUnit(summary) }}</template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
    </section>
  </PageState>
</template>
