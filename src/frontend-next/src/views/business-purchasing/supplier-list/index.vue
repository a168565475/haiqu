<script setup lang="ts">
import { computed, onMounted, useTemplateRef } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchBizSuppliers } from '@/api/businessPurchasing';
import { useListPage } from '@/hooks/use-list-page';
import type { BizSupplier, RatingKey } from '@/types/businessPurchasing';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { bizError, useBizAccess } from '../shared/biz-access';
import SupplierDialog from '../shared/supplier-dialog.vue';

const can = useBizAccess();
const dialog = useTemplateRef<InstanceType<typeof SupplierDialog>>('dialog');
const list = useListPage<BizSupplier, { q: string; is_disabled: string }>({
  filters: () => ({ q: '', is_disabled: 'false' }),
  ordering: '-overall' as string,
  fetch: state =>
    fetchBizSuppliers({
      page: state.page,
      page_size: state.pageSize,
      q: state.filters.q || undefined,
      is_disabled: state.filters.is_disabled || undefined,
      ordering: state.ordering
    }),
  errorMessage: error => bizError(error, '供应商加载失败，请稍后重试。')
});
const { rows, total, loading, error: listError, draft, state, hasFilters } = list;
const RATINGS: { key: RatingKey; label: string }[] = [
  { key: 'quality', label: '品质' },
  { key: 'price', label: '价格' },
  { key: 'delivery', label: '交期' },
  { key: 'cooperation', label: '配合度' }
];

/** 点表头按这一项排；再点反过来，第三下回到按综合排 */
const sorting = computed(() => ({
  prop: state.ordering.replace('-', ''),
  order: state.ordering.startsWith('-') ? ('descending' as const) : ('ascending' as const)
}));
const sort = ({ prop, order }: { prop: string | null; order: string | null }) =>
  list.changeOrdering(prop && order ? `${order === 'descending' ? '-' : ''}${prop}` : undefined);
const SORT_ORDERS = ['descending', 'ascending', null] as const;

onMounted(list.load);
</script>

<template>
  <ListPage title="供应商">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton v-if="can('change_bizsupplier')" type="primary" :icon="Plus" @click="dialog?.open()">
        新建供应商
      </ElButton>
    </template>
    <template #filters>
      <ListFilters label="供应商查询" @search="list.search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索供应商" placeholder="名称、拼音、产品" @search="list.search" />
        <ElSelect v-model="draft.is_disabled" clearable aria-label="状态" placeholder="状态：全部">
          <ElOption label="在用" value="false" />
          <ElOption label="停用" value="true" />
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
      error-title="供应商加载失败"
      :default-sort="sorting"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
      @sort-change="sort"
    >
      <ElTableColumn label="供应商名称" min-width="200" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <ElButton class="px-0!" link type="primary" @click="dialog?.open(row.id)">{{ row.full_name }}</ElButton>
        </template>
      </ElTableColumn>
      <ElTableColumn label="简称" prop="short_name" min-width="70" show-overflow-tooltip />
      <ElTableColumn label="联系人" prop="contact" min-width="76" show-overflow-tooltip />
      <ElTableColumn label="联系电话" prop="phone" min-width="118" show-overflow-tooltip />
      <ElTableColumn label="擅长产品" prop="strengths" min-width="130" show-overflow-tooltip />
      <ElTableColumn label="综合" prop="overall" width="80" sortable="custom" :sort-orders="[...SORT_ORDERS]">
        <template #default="{ row }">
          <strong v-if="row.overall" class="font-600">{{ row.overall }}</strong>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn
        v-for="item in RATINGS"
        :key="item.key"
        :label="item.label"
        :prop="item.key"
        width="106"
        sortable="custom"
        :sort-orders="[...SORT_ORDERS]"
      >
        <template #default="{ row }">
          <ElRate
            v-if="(row as BizSupplier)[item.key]"
            :model-value="(row as BizSupplier)[item.key] ?? 0"
            disabled
            size="small"
            :aria-label="`${item.label} ${(row as BizSupplier)[item.key]} 星`"
          />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="录入采购" prop="recorded_by" min-width="96" show-overflow-tooltip />
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <StatusTag :label="row.is_disabled ? '停用' : '在用'" :tone="row.is_disabled ? 'neutral' : 'done'" />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的供应商' : '还没有供应商' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
    <SupplierDialog ref="dialog" @saved="list.load" @removed="list.load" />
  </ListPage>
</template>

<style scoped>
/* 五颗星刚好放进一格 */
.el-rate {
  --el-rate-icon-margin: 2px;

  overflow: hidden;
}
</style>
