<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Printer } from '@element-plus/icons-vue';
import { fetchBomChanges } from '@/api/bomChanges';
import { fetchBomPurchaseResults } from '@/api/bomPurchasing';
import { fetchBom } from '@/api/boms';
import { apiErrorMessage } from '@/utils/api-error';
import { formatQuantity } from '@/utils/format';
import BomChangeRecords from '@/components/boms/bom-change-records.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { useAuthStore } from '@/stores/auth';
import type { BomDetail } from '@/types/bom';
import type { BomChangeRecord } from '@/types/bomChange';
import type { BomPurchaseResult } from '@/types/bomPurchasing';
import BomPrint from '../modules/bom-print.vue';
import { sortSections } from '../section-order';
import PurchaseResults from './modules/purchase-results.vue';
import SectionTable from './modules/section-table.vue';
import { sectionAnchor, useSectionOutline } from './use-section-outline';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const loading = ref(true);
const errorMessage = ref('');
const bom = ref<BomDetail | null>(null);
const changes = ref<BomChangeRecord[]>([]);
const purchases = ref<BomPurchaseResult[]>([]);
const canEdit = computed(() => auth.hasPermission('boms.change_bom'));
const bomId = computed(() => String(route.params.bomId || ''));

const sections = computed(() => sortSections(bom.value?.sections || []));
const totalLines = computed(() => sections.value.reduce((sum, section) => sum + section.lines.length, 0));
const quantityChanged = computed(() => Number(bom.value?.order_quantity) !== Number(bom.value?.current_order_quantity));

/** 用料分区后面的补充内容，没有就不显示 */
const extras = computed(() =>
  [
    {
      key: 'purchases',
      title: '采购情况',
      count: purchases.value.length,
      note: `${purchases.value.length} 处和 BOM 不一样`
    },
    { key: 'changes', title: '修改记录', count: changes.value.length, note: `${changes.value.length} 次` }
  ].filter(item => item.count)
);

const documentScroller = ref<HTMLElement | null>(null);
const { activeSectionIndex, scrollToSection, updateActiveSection } = useSectionOutline(
  documentScroller,
  computed(() => sections.value.length + extras.value.length)
);

const status = computed(() =>
  bom.value?.status === 'VERIFIED'
    ? ({ label: '已确认', tone: 'active' } as const)
    : ({ label: '待确认', tone: 'waiting' } as const)
);

const facts = computed(() => {
  const current = bom.value;
  if (!current) return [];
  const planned = { label: '当前计划数量', value: formatQuantity(current.current_order_quantity) };
  return [
    { label: '版本', value: `V${current.version_number}` },
    { label: '生产任务单', value: current.production_task_number || '—' },
    { label: '销售订单', value: current.source_sales_order_number || '未关联' },
    { label: '客户', value: current.customer_name || '—' },
    { label: '产品编码', value: current.product_code_snapshot || current.product_number_snapshot || '—' },
    { label: '产品名称', value: current.product_name_snapshot || '—' },
    { label: '产品规格', value: current.specification_snapshot || '—' },
    { label: 'BOM 计算数量', value: formatQuantity(current.order_quantity) },
    ...(quantityChanged.value ? [planned] : [])
  ];
});

/** 只是补充资料，读不到不影响看 BOM */
async function loadExtras() {
  [purchases.value, changes.value] = await Promise.all([
    fetchBomPurchaseResults(bomId.value).catch(() => []),
    fetchBomChanges(bomId.value).catch(() => [])
  ]);
}

async function loadPage() {
  loading.value = true;
  errorMessage.value = '';
  try {
    bom.value = await fetchBom(bomId.value);
  } catch (cause) {
    errorMessage.value = apiErrorMessage(cause, { fallback: 'BOM 预览加载失败。' });
  } finally {
    loading.value = false;
  }
}

function goBack() {
  router.push(canEdit.value ? { name: 'bom-edit', params: { bomId: bomId.value } } : { name: 'boms' });
}

function printPage() {
  window.print();
}

onMounted(() => {
  loadPage();
  loadExtras();
});
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="BOM 预览加载失败" @retry="loadPage">
    <section v-if="bom && !loading" class="h-full flex-col gap-12px" aria-label="BOM 预览与打印">
      <BomPrint :bom="bom" :sections="sections" />
      <DetailHeader class="shrink-0" :title="`BOM 预览 ${bom.bom_number}`" :status="status" :facts="facts">
        <template #actions>
          <ElButton @click="goBack">{{ canEdit ? '返回编辑' : '返回列表' }}</ElButton>
          <ElButton type="primary" :icon="Printer" @click="printPage">打印</ElButton>
        </template>
      </DetailHeader>
      <ElAlert
        v-if="quantityChanged"
        class="shrink-0"
        type="warning"
        :closable="false"
        :title="`当前计划数量与本版 BOM 不同，以下计算沿用本版 BOM 数量 ${formatQuantity(bom.order_quantity)}。`"
      />
      <div class="min-h-0 flex flex-1 gap-12px">
        <nav class="section-outline" aria-label="物料分区目录">
          <button
            v-for="(section, index) in sections"
            :key="section.id"
            type="button"
            :class="{ 'is-active': index === activeSectionIndex }"
            :aria-current="index === activeSectionIndex ? 'location' : undefined"
            @click="scrollToSection(index)"
          >
            <span>{{ section.title }}</span>
            <span class="text-secondary">{{ section.lines.length }}</span>
          </button>
          <button
            v-for="(extra, index) in extras"
            :key="extra.key"
            type="button"
            :class="{ 'is-active': sections.length + index === activeSectionIndex }"
            :aria-current="sections.length + index === activeSectionIndex ? 'location' : undefined"
            @click="scrollToSection(sections.length + index)"
          >
            <span>{{ extra.title }}</span>
            <span class="text-secondary">{{ extra.count }}</span>
          </button>
          <p class="outline-total">
            <span>合计</span>
            <span>{{ totalLines }} 条</span>
          </p>
        </nav>
        <div
          ref="documentScroller"
          class="min-w-0 flex-col flex-1 gap-12px overflow-auto"
          role="region"
          aria-label="BOM 只读明细"
          @scroll="updateActiveSection"
        >
          <PagePanel
            v-for="(section, index) in sections"
            :id="sectionAnchor(index)"
            :key="section.id"
            class="shrink-0"
            :title="section.title"
            :note="`${section.lines.length} 条`"
            flush
          >
            <SectionTable :section="section" :sections="sections" :order-quantity="bom.order_quantity" />
          </PagePanel>
          <PagePanel
            v-for="(extra, index) in extras"
            :id="sectionAnchor(sections.length + index)"
            :key="extra.key"
            class="shrink-0"
            :title="extra.title"
            :note="extra.note"
            flush
          >
            <PurchaseResults v-if="extra.key === 'purchases'" :rows="purchases" />
            <BomChangeRecords v-else :records="changes" />
          </PagePanel>
          <p v-if="!sections.length" class="py-40px text-center text-secondary">暂无用料分区</p>
        </div>
      </div>
    </section>
    <template #actions>
      <ElButton @click="router.push({ name: 'boms' })">返回列表</ElButton>
    </template>
  </PageState>
</template>

<style scoped lang="scss">
.section-outline {
  display: flex;
  width: 168px;
  flex: none;
  flex-direction: column;
  align-self: flex-start;
  gap: 2px;
  padding: 8px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);

  button,
  .outline-total {
    display: flex;
    justify-content: space-between;
    padding: 6px 8px;
  }

  button {
    border-radius: var(--erp-radius-control);
    color: inherit;
    background: transparent;

    &:hover {
      background: var(--erp-color-hover);
    }

    &.is-active {
      color: var(--erp-color-selected-text);
      font-weight: 500;
      background: var(--erp-color-selected);
    }
  }

  .outline-total {
    margin-top: 4px;
    border-top: 1px solid var(--erp-color-border-subtle);
    color: var(--erp-color-text-secondary);
  }
}
</style>
