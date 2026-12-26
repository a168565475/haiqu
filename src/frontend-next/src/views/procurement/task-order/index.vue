<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import DraftNotice from '@/components/assistant/draft-notice.vue';
import StatusTag from '@/components/list/status-tag.vue';
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseProblemReason, PurchaseSkipReason, TaskOrderLine } from '@/types/taskOrder';
import PurchaseSetPricingDialog from '../PurchaseSetPricingDialog.vue';
import { purchaseMaterialName, purchaseMaterialSpecification } from '../purchaseMaterialDisplay';
import ProductCell from '../order-list/modules/product-cell.vue';
import BulkFill from './modules/bulk-fill.vue';
import BomChangesDialog from './modules/bom-changes-dialog.vue';
import BuyMoreDialog from './modules/buy-more-dialog.vue';
import FlagDialog from './modules/flag-dialog.vue';
import PendingTable from './modules/pending-table.vue';
import PlaceDialog from './modules/place-dialog.vue';
import SkipDialog from './modules/skip-dialog.vue';
import SupplierTable from './modules/supplier-table.vue';
import { categoryOf, demandText, skipReasons } from './task-lines';
import type { TaskLineDraft } from './task-lines';
import { provideTaskOrder } from './task-order-context';
import { useDraftFill } from './use-draft-fill';
import { usePlaceOrder } from './use-place-order';
import { useTaskOrder } from './use-task-order';

/** 采购单：上面是还没下单的物料，下面是已经下给各家的 */
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const order = useTaskOrder(String(route.params.taskId));
provideTaskOrder(order);
const {
  setFormPage,
  page,
  loading,
  loadError,
  actionError,
  busy,
  canEdit,
  canPlace,
  canWriteLines,
  canCreateSupplier,
  canReadSupplierSheets,
  taskLines,
  skippedLines,
  blockedLines,
  flaggedLines,
  orderedLines,
  ready,
  readyTotal,
  products,
  totalQuantity,
  waitingProducts,
  options,
  setSource,
  setCandidates,
  defaultSetQuantity,
  editingSetId
} = order;

const orderedCard = ref<HTMLElement | null>(null);
const { review, openReview, closeReview, place } = usePlaceOrder(order, async () => {
  await nextTick();
  orderedCard.value?.scrollIntoView({ behavior: 'smooth', block: 'start' });
});

const { assistantDraft, fillDraft, draftCellClass } = useDraftFill(order);
const stopWaiting = watch(page, value => {
  if (!value) return;
  stopWaiting();
  fillDraft();
});

const skipping = ref<TaskLineDraft | null>(null);
const flagging = ref<TaskLineDraft | null>(null);
const buyingMore = ref(false);
const supplierCreateVisible = ref(false);
const bomChangesOpen = ref(false);
const bomChanges = computed(() => page.value?.bom_changes ?? []);
/** 上次点“知道了”以后 BOM 又改过 */
const bomChangeNotice = computed(() => {
  const unread = bomChanges.value.filter(record => record.is_new);
  if (!unread.length) return '';
  const count = unread.reduce((total, record) => total + record.changes.length, 0);
  return `BOM 在 ${formatDate(unread[0].confirmed_at).slice(5)} 改过，${count} 处有变化`;
});

const canEditBom = computed(
  () => canOpenPage('bom-edit', auth) && (auth.user?.is_superuser || auth.hasPermission('boms.change_bom'))
);
/** BOM 有问题的行，加上采购自己标的，和因为 BOM 在改先不能下的行 */
const problems = computed(() => [
  ...flaggedLines.value.map(line => ({
    key: line.id,
    name: purchaseMaterialName(line.source_snapshot),
    note: [purchaseMaterialSpecification(line.source_snapshot), demandText(line)].filter(Boolean).join(' · '),
    reason: `采购标记：${line.problem_text}`,
    bomId: null,
    flagged: line as TaskOrderLine | null
  })),
  ...(page.value?.problem_lines ?? []).map(line => ({
    key: line.bom_line_id,
    name: line.name,
    note: `${line.product_name} · ${line.section_title}第 ${line.line_number} 行`,
    reason: line.reason,
    bomId: line.bom_id as string | null,
    flagged: null
  })),
  ...blockedLines.value.map(line => ({
    key: line.id,
    name: purchaseMaterialName(line.source_snapshot),
    note: demandText(line),
    reason: line.blocked_reason,
    bomId: null,
    flagged: null
  }))
]);
const leftCount = computed(() => taskLines.value.length - ready.value.length);
const closedText = computed(() => {
  if (page.value?.closed === 'OFFLINE') return '这张单标为已采购，不用在系统里下单。';
  return page.value?.closed ? '这张采购单已经完成。' : '';
});

async function hideBomChanges() {
  await order.hideBomChanges();
  bomChangesOpen.value = false;
}

async function confirmSkip(reason: PurchaseSkipReason) {
  const line = skipping.value;
  if (line && (await order.skip(line.task_line, reason))) skipping.value = null;
}

async function confirmFlag(reason: PurchaseProblemReason, note: string) {
  const line = flagging.value;
  if (line && (await order.flag(line.task_line, reason, note))) flagging.value = null;
}

function confirmBuyMore(ids: string[]) {
  order.buyMore(ids);
  buyingMore.value = false;
}
</script>

<template>
  <section :ref="setFormPage" class="h-full flex-col gap-14px overflow-auto" aria-label="采购单">
    <div v-if="loadError && !page" class="task-card flex-col-center gap-12px p-40px" role="alert">
      <strong class="text-15px font-600">采购单打不开</strong>
      <p class="text-secondary">{{ loadError }}</p>
      <div class="flex gap-8px">
        <ElButton @click="router.push({ name: 'purchase-orders' })">返回采购单</ElButton>
        <ElButton class="ml-0!" type="primary" @click="order.load()">重新读取</ElButton>
      </div>
    </div>

    <template v-else>
      <header class="task-card shrink-0 px-16px py-10px">
        <div class="min-h-32px flex flex-wrap items-center gap-x-20px gap-y-4px">
          <h1 class="text-18px font-600 leading-26px">{{ page?.task_number ?? '采购单' }}</h1>
          <StatusTag v-if="page?.closed" tone="done" label="已采购" />
          <template v-if="page">
            <ProductCell :products="products" show-quantity />
            <span>{{ products[0]?.specification }}</span>
            <span>{{ products[0]?.color }}</span>
            <span>
              <span class="text-secondary">订单量</span>
              {{ totalQuantity }}
            </span>
            <span v-if="page.delivery_date">
              <span class="text-secondary">订单交期</span>
              {{ formatDate(page.delivery_date) }}
            </span>
          </template>
          <div class="ml-auto flex gap-8px">
            <ElButton v-if="bomChanges.length" @click="bomChangesOpen = true">BOM 修改记录</ElButton>
            <ElButton
              v-if="canEdit && canCreateSupplier"
              class="ml-0!"
              :disabled="!canWriteLines"
              @click="supplierCreateVisible = true"
            >
              新建供应商
            </ElButton>
            <ElButton
              v-if="canPlace && taskLines.length"
              class="ml-0!"
              :disabled="busy"
              @click="order.setOffline(true)"
            >
              标为已采购
            </ElButton>
            <ElButton
              v-if="page?.closed === 'OFFLINE' && order.canAdd.value"
              class="ml-0!"
              :loading="busy"
              @click="order.setOffline(false)"
            >
              撤销已采购
            </ElButton>
            <ElButton class="ml-0!" @click="router.push({ name: 'purchase-orders' })">返回</ElButton>
          </div>
        </div>
        <p v-if="waitingProducts.length && !page?.closed" class="mt-4px text-warning" data-testid="waiting-products">
          <template v-for="(item, index) in waitingProducts" :key="item.product_line_id">
            {{ index ? '；' : '' }}{{ [item.product_name, item.color_name].filter(Boolean).join(' ') }}：{{
              item.blocked_reason
            }}
          </template>
          ，确认后自动加进来
        </p>
        <p v-if="bomChangeNotice" class="mt-4px flex-y-center gap-12px text-warning" data-testid="bom-change-notice">
          {{ bomChangeNotice }}
          <ElButton link type="primary" @click="bomChangesOpen = true">查看</ElButton>
          <ElButton v-if="order.canAdd.value" class="ml-0!" link type="primary" @click="hideBomChanges">
            知道了
          </ElButton>
        </p>
      </header>

      <DraftNotice :draft="assistantDraft" />

      <section class="task-card flex-none" aria-label="采购明细">
        <header class="card-head">
          <h2>采购明细</h2>
          <span class="text-secondary">{{ taskLines.length }} 项</span>
          <BulkFill v-if="canEdit" class="ml-auto" />
        </header>
        <PendingTable :cell-class="draftCellClass" @skip="skipping = $event" @flag="flagging = $event" />
        <p v-if="closedText" class="px-16px py-10px text-secondary">{{ closedText }}</p>
        <footer v-if="canEdit" class="card-foot">
          <p v-if="actionError" class="basis-full text-danger" role="alert">{{ actionError }}</p>
          <span v-if="ready.length" class="mr-auto" data-testid="order-summary">
            可以下单
            <strong>{{ ready.length }}</strong>
            项，合计
            <strong>¥{{ readyTotal }}</strong>
            <template v-if="leftCount">
              ；还有
              <strong>{{ leftCount }}</strong>
              项没填全，留着下次再下
            </template>
          </span>
          <span v-else-if="taskLines.length" class="mr-auto">供应商、数量、单价、交期都填了才能下单。</span>
          <span v-else class="mr-auto text-secondary">没有要下单的物料了。</span>
          <ElButton :disabled="!taskLines.length || !canWriteLines" @click="order.save">保存</ElButton>
          <ElButton
            v-if="canPlace"
            class="ml-0!"
            type="primary"
            :disabled="!taskLines.length || !canWriteLines"
            @click="openReview"
          >
            下单
          </ElButton>
        </footer>
      </section>

      <section v-if="problems.length" class="task-card flex-none" aria-label="先不能下单的物料">
        <header class="card-head">
          <h2>先不能下单的物料</h2>
          <span class="text-secondary">{{ problems.length }} 项，不影响其他物料下单</span>
        </header>
        <ElTable :data="problems" row-key="key" :show-header="false" data-testid="problem-lines">
          <ElTableColumn min-width="260">
            <template #default="{ row }">
              <strong class="font-600">{{ row.name }}</strong>
              <span class="ml-8px text-12px text-secondary">{{ row.note }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn min-width="240">
            <template #default="{ row }"><StatusTag tone="danger" :label="row.reason" :title="row.reason" /></template>
          </ElTableColumn>
          <ElTableColumn width="170" align="right">
            <template #default="{ row }">
              <ElButton
                v-if="row.flagged && canEdit"
                link
                type="primary"
                :disabled="busy"
                @click="order.flag(row.flagged, '')"
              >
                撤销
              </ElButton>
              <RouterLink
                v-else-if="row.bomId && canEditBom"
                class="text-primary"
                :to="{ name: 'bom-edit', params: { bomId: row.bomId }, query: { line: row.key } }"
              >
                去 BOM 改这一行 →
              </RouterLink>
              <RouterLink
                v-else-if="row.bomId"
                class="text-primary"
                :to="{ name: 'bom-preview', params: { bomId: row.bomId } }"
              >
                看 BOM →
              </RouterLink>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>

      <section v-if="skippedLines.length" class="task-card flex-none" aria-label="不买的物料">
        <header class="card-head">
          <h2>不买的物料</h2>
          <span class="text-secondary">{{ skippedLines.length }} 项</span>
        </header>
        <ElTable :data="skippedLines" row-key="id" :show-header="false" data-testid="skipped-lines">
          <ElTableColumn min-width="260">
            <template #default="{ row }">
              <strong class="font-600">{{ purchaseMaterialName(row.source_snapshot) }}</strong>
            </template>
          </ElTableColumn>
          <ElTableColumn min-width="160" align="right">
            <template #default="{ row }">{{ demandText(row) }}</template>
          </ElTableColumn>
          <ElTableColumn min-width="140">
            <template #default="{ row }">
              <StatusTag tone="neutral" :label="skipReasons[row.skip_reason as PurchaseSkipReason]" />
            </template>
          </ElTableColumn>
          <ElTableColumn width="100" align="right">
            <template #default="{ row }">
              <ElButton v-if="canEdit" link type="primary" :disabled="busy" @click="order.skip(row, '')">撤销</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>

      <section ref="orderedCard" class="task-card flex-none" aria-label="已下单">
        <header class="card-head">
          <h2>已下单</h2>
          <span v-if="page?.suppliers.length" class="text-secondary">
            {{ new Set(page.suppliers.map(row => row.supplier_id)).size }} 家供应商
          </span>
          <ElButton
            v-if="canEdit && orderedLines.length"
            class="ml-auto"
            link
            type="primary"
            :disabled="busy"
            @click="buyingMore = true"
          >
            再买一些
          </ElButton>
        </header>
        <SupplierTable v-loading="loading" :rows="page?.suppliers ?? []" :can-read="canReadSupplierSheets" />
      </section>
    </template>

    <PlaceDialog v-if="review" :review="review" :saving="busy" @close="closeReview" @place="place" />
    <SkipDialog
      v-if="skipping"
      :name="purchaseMaterialName(skipping)"
      :saving="busy"
      @close="skipping = null"
      @confirm="confirmSkip"
    />
    <BomChangesDialog
      v-if="bomChangesOpen"
      :records="bomChanges"
      :show-product="(page?.products.length ?? 0) > 1"
      :can-hide="Boolean(bomChangeNotice) && order.canAdd.value"
      @close="bomChangesOpen = false"
      @hide="hideBomChanges"
    />
    <FlagDialog
      v-if="flagging"
      :name="purchaseMaterialName(flagging)"
      :saving="busy"
      @close="flagging = null"
      @confirm="confirmFlag"
    />
    <BuyMoreDialog v-if="buyingMore" :lines="orderedLines" @close="buyingMore = false" @confirm="confirmBuyMore" />
    <SupplierCreateDrawer
      v-if="supplierCreateVisible"
      v-model:visible="supplierCreateVisible"
      @created="order.addCreatedSupplier"
    />
    <PurchaseSetPricingDialog
      v-if="setSource"
      :key="editingSetId"
      :source="setSource"
      :lines="setCandidates"
      :suppliers="options.suppliers"
      :default-quantity="defaultSetQuantity"
      :category="categoryOf(setSource)"
      @apply="order.saveSet"
      @close="editingSetId = ''"
    />
  </section>
</template>

<style scoped lang="scss">
.task-card {
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 6%);
}

.card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-height: 56px;
  padding: 12px 16px;

  h2 {
    font-size: 15px;
    font-weight: 600;
    line-height: 24px;
  }
}

.task-card :deep(.el-table) {
  th:first-child .cell,
  td:first-child .cell {
    padding-left: 16px;
  }
}

// 行很多时，合计和两个按钮一直看得见
.card-foot {
  position: sticky;
  z-index: 5;
  bottom: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid var(--erp-color-border);
  border-radius: 0 0 var(--erp-radius-surface) var(--erp-radius-surface);
  background: var(--erp-color-surface);

  strong {
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }
}
</style>
