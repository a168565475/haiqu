<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchTemplateSets, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { TemplateSetSummary, TemplateStatus } from '@/types/outreach';
import { formatDayOffsets, templateStatusLabel } from '../templateDisplay';
import CreateDialog from './modules/create-dialog.vue';
import { templateTone } from './template-status';

const router = useRouter();
const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('outreach.view_templateset'));
const canCreate = computed(() => auth.hasPermission('outreach.add_templateset'));
const canChange = computed(() => auth.hasPermission('outreach.change_templateset'));
const createVisible = ref(false);

/** 接口一次返回全部模板（最多 100 套），在本页分页 */
async function fetchPage({ page, pageSize }: { page: number; pageSize: number }) {
  const { data } = await fetchTemplateSets();
  return {
    data: data.slice((page - 1) * pageSize, page * pageSize),
    meta: { total: data.length, total_pages: Math.ceil(data.length / pageSize) }
  };
}

const list = useListPage<TemplateSetSummary, Record<string, never>>({
  filters: () => ({}),
  ordering: '',
  fetch: fetchPage,
  errorMessage: outreachErrorMessage,
  refreshOnReturn: true
});
const { rows, total, loading, error, state, load } = list;

const editorRoute = (id: string) => ({ name: 'outreach-template-editor', params: { id } });
const statusTag = (status: TemplateStatus) => ({ label: templateStatusLabel[status], tone: templateTone[status] });
const openLabel = (row: TemplateSetSummary) => (canChange.value && !row.approved_at ? '编辑' : '查看');

function open(row: TemplateSetSummary) {
  router.push(editorRoute(row.id));
}

/** 整行可点；点到行里的链接和按钮时由它们自己处理 */
function handleRowClick(row: TemplateSetSummary, _column: unknown, event: Event) {
  if (!(event.target as Element).closest('a, button')) open(row);
}

onMounted(() => {
  if (canView.value) load();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看开发信模板" :image-size="72" />
  <ListPage v-else title="开发信模板">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="createVisible = true">新建版本</ElButton>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="开发信模板加载失败"
      :row-style="{ cursor: 'pointer' }"
      @row-click="handleRowClick"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="版本" min-width="140">
        <template #default="{ row }"><CellLink :to="editorRoute(row.id)" :text="row.version" /></template>
      </ElTableColumn>
      <ElTableColumn label="名称" min-width="240">
        <template #default="{ row }">
          {{ row.name }}
          <StatusTag v-if="row.is_sample" label="示例" tone="waiting" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="封数" width="64" align="right">
        <template #default="{ row }">{{ row.day_offsets.length }} 封</template>
      </ElTableColumn>
      <ElTableColumn label="发送日" min-width="240" show-overflow-tooltip>
        <template #default="{ row }">{{ formatDayOffsets(row.day_offsets) }}</template>
      </ElTableColumn>
      <ElTableColumn label="语言" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.languages.join('、') || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="88">
        <template #default="{ row }"><StatusTag v-bind="statusTag(row.status)" /></template>
      </ElTableColumn>
      <ElTableColumn label="审定" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.approved_at ? `${row.approved_by_name || '系统'} · ${formatDate(row.approved_at)}` : '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择 ${row.version} 的操作`"
            :actions="[{ key: 'open', label: openLabel(row) }]"
            @select="open(row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">还没有模板</strong>
        <ElButton v-if="canCreate" type="primary" @click="createVisible = true">新建版本</ElButton>
      </template>
    </ListTable>

    <CreateDialog v-model="createVisible" />
  </ListPage>
</template>
