<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import { fetchOutboundMessages, fetchOutboundOptions, outreachErrorMessage } from '@/api/outreach';
import { useListPage } from '@/hooks/use-list-page';
import { formatDateTime } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { OutboundMessage, OutreachChoice } from '@/types/outreach';
import MessageDialog from './modules/message-dialog.vue';
import { outboundTone } from './outbound-status';
import { useOutboundDetail } from './use-outbound-detail';

const newFilters = () => ({ q: '', status: '', owner: '' });

const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('mailer.view_outboundmessage'));
const canCancel = computed(() => auth.hasPermission('mailer.change_outboundmessage'));

const list = useListPage<OutboundMessage, ReturnType<typeof newFilters>>({
  filters: newFilters,
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchOutboundMessages({
      page,
      page_size: pageSize,
      q: filters.q || undefined,
      status: filters.status || undefined,
      owner: filters.owner || undefined
    }),
  errorMessage: outreachErrorMessage
});
const { rows, total, loading, error, draft, state, hasFilters, load } = list;

const statuses = ref<OutreachChoice[]>([]);
const owners = ref<OutreachChoice[]>([]);

async function loadOptions() {
  try {
    const options = await fetchOutboundOptions();
    statuses.value = options.statuses;
    owners.value = options.owners;
  } catch {
    // 取不到选项不影响看记录，列表本身会显示错误
  }
}

const { detailVisible, detailLoading, detail, cancelling, cancelError, openDetail, cancelCurrent } =
  useOutboundDetail(load);

onMounted(() => {
  if (!canView.value) return;
  load();
  loadOptions();
});
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看发送记录" :image-size="72" />
  <ListPage v-else title="发送记录">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
    </template>
    <template #filters>
      <ListFilters label="筛选发送记录" @search="list.search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索收件人、主题" placeholder="搜索收件人 / 主题" @search="list.search" />
        <ElSelect
          v-if="owners.length"
          v-model="draft.owner"
          aria-label="业务员"
          placeholder="业务员：全部"
          clearable
          filterable
        >
          <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect v-model="draft.status" aria-label="状态" placeholder="状态：全部" clearable>
          <ElOption v-for="item in statuses" :key="item.value" :label="item.label" :value="item.value" />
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
      error-title="发送记录加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="收件人" min-width="190" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <ElButton link type="primary" @click="openDetail(row)">{{ row.to_address }}</ElButton>
        </template>
      </ElTableColumn>
      <ElTableColumn label="主题" prop="subject" min-width="190" show-overflow-tooltip />
      <ElTableColumn v-if="owners.length" label="业务员" width="84" show-overflow-tooltip>
        <template #default="{ row }">{{ row.owner_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="发件地址" prop="from_address" min-width="160" show-overflow-tooltip />
      <ElTableColumn label="状态" width="88">
        <template #default="{ row }">
          <StatusTag :label="row.status_label" :tone="outboundTone(row.status)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="畅邮回执" min-width="104" show-overflow-tooltip>
        <template #default="{ row }">{{ row.provider_text || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="计划 / 发送时间" width="136">
        <template #default="{ row }">
          {{ formatDateTime(row.sent_at || row.scheduled_at || row.created_at) }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="打开" width="88">
        <template #default="{ row }">
          <ElTooltip
            v-if="row.opened_at"
            :content="`第一次 ${formatDateTime(row.opened_at)}，共 ${row.open_count} 次`"
            placement="top"
          >
            <span class="text-success font-500">已打开 {{ row.open_count }}</span>
          </ElTooltip>
          <span v-else class="text-secondary">{{ row.open_tracked ? '未打开' : '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="原因" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.error_text || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`选择 ${row.to_address} 的操作`"
            :actions="[{ key: 'detail', label: '详情' }]"
            @select="openDetail(row)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的邮件' : '还没有发出过邮件' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <MessageDialog
      v-model="detailVisible"
      :detail="detail"
      :loading="detailLoading"
      :can-cancel="canCancel"
      :cancelling="cancelling"
      :error="cancelError"
      @cancel="cancelCurrent"
    />
  </ListPage>
</template>
