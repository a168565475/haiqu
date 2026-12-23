<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { fetchSuppressionReasons, fetchSuppressions, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import { useAuthStore } from '@/stores/auth';
import type { OutreachChoice, Suppression } from '@/types/outreach';
import CreateDialog from './modules/create-dialog.vue';

const newFilters = () => ({ q: '', reason: '' });

const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('mailer.view_suppression'));
const canCreate = computed(() => auth.hasPermission('mailer.add_suppression'));

const list = useListPage<Suppression, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchSuppressions({
      page,
      page_size: pageSize,
      q: filters.q || undefined,
      reason: filters.reason || undefined
    }),
  errorMessage: outreachErrorMessage
});
const { rows, total, loading, error, draft, state, hasFilters, load } = list;

const reasons = ref<OutreachChoice[]>([]);
const createVisible = ref(false);

async function loadReasons() {
  try {
    reasons.value = await fetchSuppressionReasons();
  } catch {
    // 取不到选项不影响看名单，列表本身会显示错误
  }
}

onMounted(() => {
  if (!canView.value) return;
  load();
  loadReasons();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看禁止发送名单" :image-size="72" />
  <ListPage v-else title="禁止发送名单">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="createVisible = true">加入名单</ElButton>
    </template>
    <template #filters>
      <ListFilters label="筛选禁止发送名单" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索邮箱、域名、说明"
          placeholder="搜索邮箱 / 域名 / 说明"
          @search="list.search"
        />
        <ElSelect v-model="draft.reason" aria-label="原因" placeholder="原因：全部" clearable>
          <ElOption v-for="item in reasons" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="禁止发送名单加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="邮箱 / 域名" min-width="240" show-overflow-tooltip>
        <template #default="{ row }">{{ row.email || `整个域名 @${row.domain}` }}</template>
      </ElTableColumn>
      <ElTableColumn label="原因" prop="reason_label" min-width="120" show-overflow-tooltip />
      <ElTableColumn label="说明" min-width="280" show-overflow-tooltip>
        <template #default="{ row }">{{ row.detail || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="加入时间" width="150">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的地址' : '名单为空' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <CreateDialog v-model="createVisible" @created="list.search" />
  </ListPage>
</template>
