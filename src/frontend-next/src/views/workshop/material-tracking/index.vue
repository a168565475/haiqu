<script setup lang="ts">
import { onMounted } from 'vue';
import { formatQuantity } from '@/utils/format';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import DetailDialog from './modules/detail-dialog.vue';
import DocumentLinks from './modules/document-links.vue';
import StageLines from './modules/stage-lines.vue';
import { groups } from './tracking-stages';
import { useTrackingDetail } from './use-tracking-detail';
import { useTrackingList } from './use-tracking-list';

const { selected, detail, detailError, openDetail, resetDetail } = useTrackingDetail();
const list = useTrackingList(resetDetail);
const { rows, total, loading, error, draft, state, taskNumber, load, search, reset } = list;

onMounted(load);
</script>

<template>
  <ListPage title="材料跟踪" data-testid="material-tracking">
    <template #filters>
      <ListFilters label="筛选材料跟踪" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.task_number"
          class="w-224px!"
          label="生产任务单号"
          placeholder="搜索生产任务单号"
          maxlength="50"
          @search="search"
        />
      </ListFilters>
    </template>

    <div class="tracking-table min-h-0 flex-col flex-1">
      <ListTable
        class="is-two-line"
        :rows="rows"
        :total="total"
        :page="state.page"
        :page-size="state.pageSize"
        :loading="loading"
        :error="error"
        error-title="材料跟踪加载失败"
        @retry="load"
        @update:page="list.changePage"
        @update:page-size="list.changePageSize"
      >
        <ElTableColumn label="任务 / 订单数量" min-width="116" fixed="left">
          <template #default="{ row }">
            <strong class="block ellipsis-text font-500" :title="row.task_number">{{ row.task_number }}</strong>
            <span class="text-12px text-secondary">{{ formatQuantity(row.order_quantity, row.order_unit) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="产品名称" prop="product_name" min-width="100" show-overflow-tooltip />
        <ElTableColumn label="颜色" min-width="88">
          <template #default="{ row }">
            <TaskColorSummary :products="row.products" :fallback="row.color" quantity-label="订单量" />
          </template>
        </ElTableColumn>
        <ElTableColumn v-for="group in groups" :key="group.label" :label="group.label" :min-width="group.width">
          <template #default="{ row }">
            <StageLines :row="row" :lines="group.lines" @open="openDetail(row, $event)" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="BOM / 包装" width="96" fixed="right">
          <template #default="{ row }">
            <DocumentLinks :row="row" @open-packaging="openDetail(row, 'packaging_requirements')" />
          </template>
        </ElTableColumn>
        <template #empty>
          <strong class="text-ink font-600">
            {{ taskNumber ? '未找到该生产任务单的可见产品' : '暂无可见产品' }}
          </strong>
          <ElButton v-if="taskNumber" @click="reset">清除筛选</ElButton>
        </template>
      </ListTable>
    </div>

    <DetailDialog :selected="selected" :detail="detail" :error="detailError" @close="resetDetail" />
  </ListPage>
</template>

<style scoped lang="scss">
// 环节多，左右留白收窄，1440 宽能一屏看完
.tracking-table :deep(.el-table .cell) {
  padding-inline: 8px;
}
</style>
