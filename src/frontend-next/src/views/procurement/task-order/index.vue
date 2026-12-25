<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import DraftNotice from '@/components/assistant/draft-notice.vue';
import StatusTag from '@/components/list/status-tag.vue';
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseSkipReason } from '@/types/taskOrder';
import PurchaseSetPricingDialog from '../PurchaseSetPricingDialog.vue';
import { purchaseMaterialName } from '../purchaseMaterialDisplay';
import { disablePastDeliveryDate } from '../order-form/use-bulk-terms';
import BulkSupplier from './modules/bulk-supplier.vue';
import BuyMoreDialog from './modules/buy-more-dialog.vue';
import PendingTable from './modules/pending-table.vue';
import PlaceDialog from './modules/place-dialog.vue';
import SkipDialog from './modules/skip-dialog.vue';
import SupplierTable from './modules/supplier-table.vue';
import { demandText, skipReasons } from './task-lines';
import type { TaskLineDraft } from './task-lines';
import { provideTaskOrder } from './task-order-context';
import { useDraftFill } from './use-draft-fill';
import { usePlaceOrder } from './use-place-order';
import { useTaskOrder } from './use-task-order';

/** 采购单：上面是待下单的行，下面是已经下给各家的 */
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
  canReadSupplierSheets,
  taskLines,
  skippedLines,
  blockedLines,
  orderedLines,
  ready,
  readyTotal,
  productText,
  productDetail,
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

const topDate = ref('');
const skipping = ref<TaskLineDraft | null>(null);
const buyingMore = ref(false);
const supplierCreateVisible = ref(false);

const canEditBom = computed(
  () => canOpenPage('bom-edit', auth) && (auth.user?.is_superuser || auth.hasPermission('boms.change_bom'))
);
/** BOM 有问题的行，加上因为 BOM 在改先不能下的行 */
const problems = computed(() => [
  ...(page.value?.problem_lines ?? []).map(line => ({
    key: line.bom_line_id,
    name: line.name,
    note: `${line.product_name} · ${line.section_title}第 ${line.line_number} 行`,
    reason: line.reason,
    bomId: line.bom_id as string | null
  })),
  ...blockedLines.value.map(line => ({
    key: line.id,
    name: purchaseMaterialName(line.source_snapshot),
    note: demandText(line),
    reason: line.blocked_reason,
    bomId: null
  }))
]);
const leftCount = computed(() => taskLines.value.length - ready.value.length);
const closedText = computed(() => {
  if (page.value?.closed === 'OFFLINE') return '这张任务单不在系统里下单。';
  return page.value?.closed ? '这张采购单已经完成。' : '';
});

function applyDate() {
  order.applyBulkDeliveryDate(topDate.value);
}

async function confirmSkip(reason: PurchaseSkipReason) {
  const line = skipping.value;
  if (line && (await order.skip(line.task_line, reason))) skipping.value = null;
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
      <header class="task-card shrink-0 px-20px py-14px">
        <div class="min-h-32px flex flex-wrap items-center gap-12px">
          <h1 class="text-18px font-600 leading-26px">采购单 · {{ page?.task_number ?? '' }}</h1>
          <StatusTag
            v-if="page?.closed"
            tone="neutral"
            :label="page.closed === 'OFFLINE' ? '不在系统里下单' : '已完成'"
          />
          <div class="ml-auto flex gap-8px">
            <ElButton v-if="canPlace" link type="primary" :disabled="busy" @click="order.setOffline(true)">
              这张不在系统里下单
            </ElButton>
            <ElButton
              v-if="page?.closed === 'OFFLINE' && order.canAdd.value"
              :loading="busy"
              @click="order.setOffline(false)"
            >
              撤销，改回在系统里下单
            </ElButton>
            <ElButton @click="router.push({ name: 'purchase-orders' })">返回</ElButton>
          </div>
        </div>
        <p v-if="page" class="mt-4px text-secondary">
          <span :title="productDetail">{{ productText }}</span>
          <template v-if="page.delivery_date">· 订单交期 {{ formatDate(page.delivery_date) }}</template>
          <template v-if="page.bom_confirmed_at">· BOM {{ formatDate(page.bom_confirmed_at) }} 确认</template>
        </p>
        <p v-if="waitingProducts.length && !page?.closed" class="mt-4px text-warning" data-testid="waiting-products">
          <template v-for="(item, index) in waitingProducts" :key="item.product_line_id">
            {{ index ? '；' : '' }}{{ [item.product_name, item.color_name].filter(Boolean).join(' ') }}：{{
              item.blocked_reason
            }}
          </template>
          ，确认后自动加进来
        </p>
      </header>

      <DraftNotice :draft="assistantDraft" />

      <section class="task-card flex-none" aria-label="待下单">
        <header class="card-head">
          <h2>待下单</h2>
          <span class="text-secondary">{{ taskLines.length }} 行</span>
          <div v-if="canEdit" class="ml-auto flex flex-wrap items-center gap-8px">
            <BulkSupplier @create="supplierCreateVisible = true" />
            <span class="ml-8px text-secondary">交期</span>
            <ElDatePicker
              v-model="topDate"
              class="top-date"
              type="date"
              value-format="YYYY-MM-DD"
              aria-label="统一交期"
              placeholder="选择交期"
              :disabled-date="disablePastDeliveryDate"
              :disabled="!canWriteLines"
            />
            <ElButton class="ml-0!" :disabled="!canWriteLines || !topDate || !taskLines.length" @click="applyDate">
              套用到全部
            </ElButton>
          </div>
        </header>
        <PendingTable :cell-class-name="draftCellClass" @skip="skipping = $event" />
        <p v-if="closedText" class="px-16px py-10px text-secondary">{{ closedText }}</p>
        <footer v-if="canEdit" class="card-foot">
          <p v-if="actionError" class="basis-full text-danger" role="alert">{{ actionError }}</p>
          <span v-if="ready.length" class="mr-auto" data-testid="order-summary">
            可以下单
            <strong>{{ ready.length }}</strong>
            行，合计
            <strong>¥{{ readyTotal }}</strong>
            <template v-if="leftCount">
              ；还有
              <strong>{{ leftCount }}</strong>
              行没填全，会留在待下单
            </template>
          </span>
          <span v-else-if="taskLines.length" class="mr-auto">
            还没有填全的行。供应商、数量、单价、交期都有了才能下单。
          </span>
          <span v-else class="mr-auto text-secondary">这张任务单没有待下单的行了。</span>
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

      <section v-if="problems.length" class="task-card flex-none" aria-label="有问题的行">
        <header class="card-head">
          <h2>有问题的行</h2>
          <span class="text-secondary">{{ problems.length }} 行，不影响其他行下单</span>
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
              <RouterLink
                v-if="row.bomId && canEditBom"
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

      <section v-if="skippedLines.length" class="task-card flex-none" aria-label="不买的行">
        <header class="card-head">
          <h2>不买的行</h2>
          <span class="text-secondary">{{ skippedLines.length }} 行</span>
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

.card-head :deep(.top-date.el-date-editor) {
  width: 148px;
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
