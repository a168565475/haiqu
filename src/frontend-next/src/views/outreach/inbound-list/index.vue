<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import { fetchInboundMails, fetchInboundSummary, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import { useAuthStore } from '@/stores/auth';
import type { InboundMail, OutreachChoice } from '@/types/outreach';
import { inboundTone } from './inbound-tone';
import DetailDialog from './modules/detail-dialog.vue';

const newFilters = () => ({ q: '', category: '', handled: 'false', ai_label: '' });

const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('outreach.view_inboundlink'));

const list = useListPage<InboundMail, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchInboundMails({
      page,
      page_size: pageSize,
      q: filters.q || undefined,
      category: filters.category || undefined,
      handled: filters.handled || undefined,
      ai_label: filters.ai_label || undefined
    }),
  errorMessage: outreachErrorMessage
});
const { rows, total, loading, error, draft, state } = list;

const categories = ref<OutreachChoice[]>([]);
const unhandled = ref(0);
const detailVisible = ref(false);
const currentId = ref<string | null>(null);

async function refreshSummary() {
  try {
    const summary = await fetchInboundSummary();
    categories.value = summary.categories.filter(item => item.value !== 'UNCLASSIFIED');
    unhandled.value = summary.unhandled;
  } catch {
    // 列表本身会显示错误
  }
}

function reload() {
  list.load();
  refreshSummary();
}

function clearAiLabel() {
  draft.ai_label = '';
  list.search();
}

function openDetail(row: InboundMail) {
  currentId.value = row.id;
  detailVisible.value = true;
}

onMounted(() => {
  if (canView.value) reload();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看收到的邮件" :image-size="72" />
  <ListPage v-else title="收到的邮件">
    <template #actions>
      <span v-if="unhandled" class="flex-y-center text-danger font-500" data-testid="unhandled">
        {{ unhandled }} 封待处理
      </span>
      <ElButton :icon="Refresh" :loading="loading" @click="reload">刷新</ElButton>
    </template>
    <template #filters>
      <ListFilters label="筛选收到的邮件" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索发件人、主题、公司、联系人"
          placeholder="发件人 / 主题 / 公司 / 联系人"
          @search="list.search"
        />
        <ElSelect v-model="draft.category" aria-label="分类" placeholder="分类：全部" clearable>
          <ElOption v-for="item in categories" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect v-model="draft.handled" aria-label="处理状态" placeholder="处理状态">
          <ElOption label="待处理" value="false" />
          <ElOption label="已处理" value="true" />
          <ElOption label="全部" value="all" />
        </ElSelect>
        <ElTag v-if="draft.ai_label" closable @close="clearAiLabel">有兴趣 / 提问</ElTag>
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
      error-title="收到的邮件加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="收到时间" width="144">
        <template #default="{ row }">{{ formatDateTime(row.received_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="分类" width="92">
        <template #default="{ row }">
          <StatusTag :label="row.category_label" :tone="inboundTone(row.category)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="发件人" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">
          <ElButton link type="primary" @click="openDetail(row)">{{ row.from_name || row.from_address }}</ElButton>
          <div v-if="row.from_name" class="ellipsis-text text-12px text-secondary">{{ row.from_address }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="主题" min-width="240" show-overflow-tooltip>
        <template #default="{ row }">
          <div class="ellipsis-text">{{ row.subject || '（无主题）' }}</div>
          <div v-if="row.ai_summary_zh" class="ellipsis-text text-12px text-secondary">{{ row.ai_summary_zh }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="客户 / 联系人" min-width="160">
        <template #default="{ row }">
          <TitleCell v-if="row.company_name" :title="row.company_name" :note="row.contact_name" />
          <span v-else class="text-secondary">对不上</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="系统处理" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.action_taken || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="负责人" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.owner_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <StatusTag :label="row.handled ? '已处理' : '待处理'" :tone="row.handled ? 'neutral' : 'waiting'" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择 ${row.from_address} 的操作`"
            :actions="[{ key: 'detail', label: '查看' }]"
            @select="openDetail(row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">
          {{ state.filters.handled === 'false' ? '没有待处理的邮件' : '还没有收到邮件' }}
        </strong>
      </template>
    </ListTable>

    <DetailDialog v-model="detailVisible" :link-id="currentId" :categories="categories" @changed="reload" />
  </ListPage>
</template>
