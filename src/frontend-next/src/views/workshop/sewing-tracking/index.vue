<script setup lang="ts">
import { onMounted } from 'vue';
import { formatQuantity } from '@/utils/format';
import DeliveryReminderFilters from '@/components/common/DeliveryReminderFilters.vue';
import DeliveryStatusTag from '@/components/common/DeliveryStatusTag.vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { SewingTrackingRow } from '@/types/sewingTracking';
import LabeledLines from './modules/labeled-lines.vue';
import { dispatchDates, receivedQuantities, returnDates, sentQuantities, unitPriceText } from './sewing-display';
import { useSewingList } from './use-sewing-list';

const list = useSewingList();
const { rows, total, loading, error, draft, state, followUp, load, search, reset } = list;

const partLabel = (row: SewingTrackingRow) =>
  [row.part_name, row.process === 'SCREEN_PRINTING' ? '丝印' : '车缝'].filter(Boolean).join(' · ');

onMounted(load);
</script>

<template>
  <ListPage title="布面跟踪单" data-testid="sewing-tracking">
    <template #filters>
      <ListFilters label="筛选布面跟踪单" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.task_number"
          class="w-224px!"
          label="生产任务单号"
          placeholder="搜索生产任务单号"
          maxlength="50"
          @search="search"
        />
        <DeliveryReminderFilters v-model:follow-up="followUp" v-model:owner="draft.owner" @apply="search" />
      </ListFilters>
    </template>

    <div class="sewing-table min-h-0 flex-col flex-1">
      <ListTable
        class="is-two-line"
        :rows="rows"
        :total="total"
        :page="state.page"
        :page-size="state.pageSize"
        :loading="loading"
        :error="error"
        error-title="布面跟踪单加载失败"
        @retry="load"
        @update:page="list.changePage"
        @update:page-size="list.changePageSize"
      >
        <ElTableColumn prop="task_number" label="生产任务单号" min-width="124" fixed="left" show-overflow-tooltip />
        <ElTableColumn label="交期 / 跟进欠量" width="108">
          <template #default="{ row }">
            <DeliveryStatusTag :reminder="row.reminder" />
            <div v-if="row.reminder && row.reminder.quantity !== null" class="text-12px text-secondary">
              欠 {{ formatQuantity(row.reminder.quantity, row.reminder.unit) }}
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="图片" width="52" align="center">
          <template #default="{ row }">
            <ProductImage v-if="row.product_image_url" :src="row.product_image_url" :name="`${row.product_name}图片`" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="产品 / 部件工序" min-width="120">
          <template #default="{ row }">
            <div class="ellipsis-text" :title="row.product_name">{{ row.product_name || '—' }}</div>
            <div class="ellipsis-text text-12px text-secondary" :title="partLabel(row)">{{ partLabel(row) }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="产品颜色" min-width="88">
          <template #default="{ row }">
            <TaskColorSummary :products="row.products" :fallback="row.color" quantity-label="委外数量" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="加工点 / 电话" min-width="112">
          <template #default="{ row }">
            <div class="ellipsis-text" :title="row.factory_name">{{ row.factory_name || '—' }}</div>
            <div class="ellipsis-text text-12px text-secondary" :title="row.factory_phone">
              {{ row.factory_phone || '—' }}
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="我方发出" min-width="112">
          <template #default="{ row }"><LabeledLines :lines="sentQuantities(row)" align-end /></template>
        </ElTableColumn>
        <ElTableColumn label="加工点回厂" min-width="112">
          <template #default="{ row }"><LabeledLines :lines="receivedQuantities(row)" align-end /></template>
        </ElTableColumn>
        <ElTableColumn label="外发日期" min-width="116">
          <template #default="{ row }"><LabeledLines :lines="dispatchDates(row)" /></template>
        </ElTableColumn>
        <ElTableColumn label="回厂日期" min-width="116">
          <template #default="{ row }"><LabeledLines :lines="returnDates(row)" /></template>
        </ElTableColumn>
        <ElTableColumn label="单价" min-width="84" align="right" show-overflow-tooltip>
          <template #default="{ row }">{{ unitPriceText(row.unit_prices) || '—' }}</template>
        </ElTableColumn>
        <template #empty><span class="text-secondary">暂无符合条件的布面跟踪记录</span></template>
      </ListTable>
    </div>
  </ListPage>
</template>

<style scoped lang="scss">
// 数量和日期多，左右留白收窄，1440 宽能一屏看完
.sewing-table :deep(.el-table .cell) {
  padding-inline: 8px;
}
</style>
