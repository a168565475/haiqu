<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Refresh } from '@element-plus/icons-vue';
import { fetchSequenceResults, fetchSequences, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import { useAuthStore } from '@/stores/auth';
import type { SequenceResult, SequenceSummary } from '@/types/outreach';
import { sequenceTone } from './sequence-status';

/** 地址栏不记录空值，「全部」要有自己的写法，否则刷新后会回到待审核 */
const ALL = 'ALL';
const tabs = [
  { value: 'PENDING_REVIEW', label: '待审核' },
  { value: 'ACTIVE,PAUSED', label: '发送中' },
  { value: 'COMPLETED,STOPPED', label: '已结束' },
  { value: ALL, label: '全部' }
];
const newFilters = () => ({ status: 'PENDING_REVIEW', kind: '', q: '' });

const router = useRouter();
const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('outreach.view_sequence'));
const canChange = computed(() => auth.hasPermission('outreach.change_sequence'));

const list = useListPage<SequenceSummary, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchSequences({
      status: filters.status === ALL ? '' : filters.status,
      kind: filters.kind,
      q: filters.q,
      page,
      page_size: pageSize
    }),
  errorMessage: outreachErrorMessage,
  refreshOnReturn: true
});
const { rows, total, loading, error, draft, state, load } = list;

const results = ref<SequenceResult[]>([]);
async function loadResults() {
  try {
    results.value = await fetchSequenceResults();
  } catch {
    // 统计读不到不影响审核
  }
}

function typeLabel(row: SequenceSummary) {
  if (row.kind === 'SUPER') return row.kind_label;
  return row.variant === 'EXPLORATORY' ? '询问版' : '标准版';
}

const reviewRoute = (id: string) => ({ name: 'outreach-sequence-review', params: { id } });
const openLabel = (row: SequenceSummary) => (canChange.value && row.status === 'PENDING_REVIEW' ? '审核' : '查看');

function open(row: SequenceSummary) {
  router.push(reviewRoute(row.id));
}

/** 整行可点；点到行里的链接和按钮时由它们自己处理 */
function handleRowClick(row: SequenceSummary, _column: unknown, event: Event) {
  if (!(event.target as Element).closest('a, button')) open(row);
}

onMounted(() => {
  if (!canView.value) return;
  load();
  loadResults();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看开发信" :image-size="72" />
  <ListPage v-else title="开发信审核">
    <template #actions>
      <span v-for="item in results" :key="item.kind" class="self-center text-secondary" data-testid="letter-result">
        {{ item.label }}：发成 {{ item.sent }} 家，回信 {{ item.replied }}，有兴趣 {{ item.interested }}
      </span>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
    </template>
    <template #filters>
      <ListFilters label="筛选开发信" @search="list.search" @reset="list.reset">
        <ElRadioGroup v-model="draft.status" aria-label="状态" @change="list.search">
          <ElRadioButton v-for="tab in tabs" :key="tab.value" :value="tab.value">{{ tab.label }}</ElRadioButton>
        </ElRadioGroup>
        <ElSelect
          v-model="draft.kind"
          class="w-148px!"
          aria-label="类型"
          placeholder="类型：全部"
          clearable
          @change="list.search"
        >
          <ElOption label="标准开发信" value="STANDARD" />
          <ElOption label="超级开发信" value="SUPER" />
        </ElSelect>
        <ListSearch
          v-model="draft.q"
          label="搜索公司、联系人或邮箱"
          placeholder="公司、联系人或邮箱"
          @search="list.search"
        />
      </ListFilters>
    </template>

    <ListTable
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="开发信加载失败"
      :row-style="{ cursor: 'pointer' }"
      @row-click="handleRowClick"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="公司" min-width="200">
        <template #default="{ row }"><CellLink :to="reviewRoute(row.id)" :text="row.company_name" /></template>
      </ElTableColumn>
      <ElTableColumn label="联系人" min-width="200">
        <template #default="{ row }"><TitleCell :title="row.contact_name" :note="row.to_email" /></template>
      </ElTableColumn>
      <ElTableColumn label="类型" width="148">
        <template #default="{ row }">
          {{ typeLabel(row) }}
          <StatusTag v-if="row.needs_attention" label="留意" tone="waiting" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="语言" prop="language_code" width="64" />
      <ElTableColumn label="状态" min-width="160">
        <template #default="{ row }">
          <StatusTag :label="row.status_label" :tone="sequenceTone(row.status)" />
          <span v-if="row.stop_reason" class="mt-2px block text-12px text-secondary leading-16px">
            {{ row.stop_reason }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="负责人" width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.owner_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="生成时间" width="140">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择 ${row.company_name} 的操作`"
            :actions="[{ key: 'open', label: openLabel(row) }]"
            @select="open(row)"
          />
        </template>
      </ElTableColumn>
      <template #empty><strong class="text-ink font-600">没有开发信</strong></template>
    </ListTable>
  </ListPage>
</template>
