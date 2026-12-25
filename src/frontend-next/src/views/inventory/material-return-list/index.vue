<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Guide, Plus } from '@element-plus/icons-vue';
import { fetchMaterialReturns } from '@/api/materialReturns';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import { workbenchErrorMessage } from '@/utils/workbench';
import { onGuideRequest } from '@/components/guide/guide-request';
import { guideState } from '@/components/guide/guide-start';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { MaterialReturnRecord } from '@/types/materialReturn';
import DetailDialog from './modules/detail-dialog.vue';

const router = useRouter();
const detail = ref<MaterialReturnRecord>();
const showDetail = ref(false);

const list = useListPage({
  filters: () => ({ search: '' }),
  ordering: '',
  fetch: ({ filters, page, pageSize }) => fetchMaterialReturns({ search: filters.search, page, page_size: pageSize }),
  errorMessage: error => workbenchErrorMessage(error, '查询退料记录'),
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, hasFilters } = list;

function open(record: MaterialReturnRecord) {
  detail.value = record;
  showDetail.value = true;
}
const workshopNames = (record: MaterialReturnRecord) =>
  [...new Set(record.lines.map(line => line.workshop_name))].join('、') || '—';

const startGuide = () => router.push({ name: 'material-return-new', state: guideState });
onGuideRequest(() => ['material-return'], startGuide);

onMounted(list.load);
</script>

<template>
  <ListPage title="退料记录">
    <template #actions>
      <ElButton :icon="Guide" @click="startGuide">教我退料</ElButton>
      <ElButton type="primary" :icon="Plus" @click="router.push({ name: 'material-return-new' })">登记退料</ElButton>
    </template>

    <template #filters>
      <ListFilters label="筛选退料记录" @search="list.search" @reset="list.reset">
        <ListSearch v-model="draft.search" label="生产任务单号" placeholder="搜索生产任务单号" @search="list.search" />
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="退料记录加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
      @row-dblclick="open"
    >
      <ElTableColumn prop="task_number" label="生产任务单号" min-width="150" fixed="left" show-overflow-tooltip />
      <ElTableColumn prop="return_number" label="退料单号" min-width="160" show-overflow-tooltip />
      <ElTableColumn label="退料车间" min-width="145" show-overflow-tooltip>
        <template #default="{ row }">{{ workshopNames(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="材料项" width="88" align="right">
        <template #default="{ row }">{{ row.lines.length }}</template>
      </ElTableColumn>
      <ElTableColumn prop="actor_name" label="登记人" min-width="110" show-overflow-tooltip />
      <ElTableColumn label="登记时间" width="160">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="84" fixed="right">
        <template #default="{ row }">
          <RowActions label="记录操作" :actions="[{ key: 'view', label: '查看' }]" @select="open(row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的退料记录' : '暂无退料记录' }}</span>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <DetailDialog v-model="showDetail" :detail="detail" />
  </ListPage>
</template>
